# Guide: Pretense QA Arbiter

## Summary

Pretense QA verifies `lib/<name>.py` and companion Pretense suites (`pretense/<name>_pretense.py`) against `low/<name>.pyi` and imported contracts (`low/<iface>.pyi`, `low/<dep>.pyi`). Running `bin/check_files <target_file>` executes `uv run pretense <target_file>`. All code files are strictly read-only; editing files or running ad-hoc probes is prohibited. Clean targets passing verification are auto-submitted by `bin/get_work` with `PRETENSE_QA_AUDIT`.

On failure, audit the shortest failure trace against `low/*.pyi` and stage blame one item at a time via `bin/blame <culprit_file> "<critique>"`, then commit via `bin/submit <target_file>`. Blame `lib/<name>.py` only when the implementation violates contracted postconditions, invariants, or errors; blame `pretense/<name>_pretense.py` for invalid fixtures, overspecified oracles, missing collaborator singletons (`LifecycleResolutionError`), or post-`.violating(...)` transitions; blame `pretense/<iface>_pretense.py` or `pretense/<dep>_pretense.py` for modeling or fake-synthesis defects. Never cite tests or test line numbers when blaming `lib`, and never cite private `lib` internals when blaming `pretense`.

> META: "The Pretense QA arbiter diagnoses active Pretense test failures against low-level interface contracts without auditing passing tests or modifying code directly."

## Defect diagnosis and blame feedback

- [ ] Evaluate and submit each ready target independently from fresh `bin/check_files` output; manual `bin/submit` without staged blame is prohibited (when `bin/get_work` auto-submits all targets, conclude immediately with zero tool calls)
- [ ] Coverage omissions belong to `pretense_coverage`, not Pretense QA
- [ ] Ambiguous or contradictory specifications: if an active test failure exposes an ambiguous, underspecified, or contradictory contract in `low/<name>.pyi` or `low/<name>_impl.pyi` (where both `lib` and `pretense` satisfy incompatible readings of the specification), invoke `bin/fail <low_file> "..."` rather than guessing blame
- [ ] Mandatory blame on failure: never conclude without staging `bin/blame` and committing via `bin/submit`; never repeat identical blame across rounds (inspect `# CHANGES:` metadata and tailor remaining defects)

<!-- if experiment:structured_blame -->

- [ ] Structured blame format (mandatory under `structured_blame`; validate syntax with `bin/blame --dry-run <culprit_file> "..."` before staging):
  `bin/blame <culprit_file> "[slug:<spec.slug>] Violation: <noun phrase> Facet: <noun phrase> Lines: <range> Witness: <key_value_pairs>"`
  (or `[viol:<prefix>.<name>]` instead of `Violation:`; never combine both, and never append trailing prose outside `Detail:`).
  - `[slug:<id>]`: Must match a slug declared in `low/*.pyi` (or `<unit>.harness.wiring` for fixture/unslugged wiring defects).
  - `Violation:`: Generalized noun phrase without action verbs (max 8 words, max 120 chars; e.g. `Violation: precondition error omission`, `Violation: uncontracted negative assertion`, `Violation: unhandled exception propagation`, `Violation: postcondition divergence`).
  - `Facet:`: Domain noun phrase (max 8 words, max 120 chars); action/modal verbs (`check`, `fix`, `change`, `update`, `delete`, `remove`, `add`, `assert`, `set`, `use`, `make`, `ensure`, `replace`, `modify`, `block`, `should`, `must`, `cannot`, `need`) are strictly forbidden.
  - `Lines:` (optional): Line span in culprit file; `Steps:` / `Scenario:` (optional): Deterministic call sequence reproducing the defect.
  - `Witness:`: Literal `key=value` pairs (max 250 chars, no line numbers or prose; include Hypothesis `Failing test case:` call sequence when reported).
  - `Detail:` (optional): At most one concise sentence (max 240 chars) without foreign file paths.

<!-- else -->

- [ ] Critique format is strictly a single paragraph with zero newline characters or bulleted lists

<!-- endif -->

- [ ] Attribution purity: blame is diagnostic (location + violated contract), never prescriptive; feedback to `lib` never cites tests or test lines, and feedback to `pretense` never cites private `lib` symbols or `lib` line numbers
- [ ] Target disparity: never presume `lib/<name>.py` is guilty just because it is the check target; compare both `lib` and `pretense` against `low/*.pyi` (**contract precedence**: `low/<iface>.pyi` typed `PRECONDITIONS:`/`POSTCONDITIONS:` > `low/*_impl.pyi` `GROUNDING:` prose > real-SUT runtime behavior > branch coverage — when the real SUT contradicts `low/<iface>.pyi`, always blame `lib/<name>.py`, never `pretense/<iface>_pretense.py`)
  - Blame `lib/<name>.py` when concrete SUT behavior violates `low/*.pyi` (or when a fixed scenario test executes a `with unreachable:` / `unreachable()` block)
  - Blame `pretense/<name>_pretense.py` when tests overspecify oracles (e.g., demanding `bucket == all_results` instead of `terminal_results == union(buckets)` when non-terminal pre-existing states exist), miss `make_sut()`/`register_singleton` collaborator wiring (`LifecycleResolutionError`), mutate `self.state` (`PN_IMPL_NO_STATE_MUTATION`), access `self.real`, assert graceful returns on checked preconditions, or call the terminated adapter after `.violating(...)`
  - Blame `pretense/<iface>_pretense.py` or `pretense/<dep>_pretense.py` when state transitions, attribute models, `require_arg` / `valid` / `require(...)` gates (note: uncontracted input-domain constraints with no `*Error` in `low/*.pyi` use `valid(...)` or `require_arg(expr)` without `error=`, never `error=SomeError`), or synthesized fakes violate `low/*.pyi` (note: fakes raise `error=` when contracted, and `NoMatchingTransitionError` only when `error=` is omitted)
- [ ] Open parameters: when divergence comes from an uncontracted implementation constant (e.g. capacity, limit), blame `pretense/<name>_pretense.py` to specialize the hook rather than inlining it in `pretense/<iface>_pretense.py`
- [ ] Two-stage `unreachable()` triage: if `with unreachable:` / `unreachable()` raises `QuarantinedBlockReached` during fuzzing, blame `pretense/<name>_pretense.py` to add a fixed scenario reaching it; once a fixed scenario hits it, blame `lib/<name>.py` to remove `with unreachable:` and restore logic
- [ ] Exceptions vs. errors:
  - **`.violating(Exc)` semantics**: During `self.checked.violating(Exc).<method>(...)`, Pretense bypasses `require`/`require_arg`/`invalid`/`require_env` gates for `Exc` and invokes `inner_<method>` so the real SUT raises `Exc`. Real-binding `inner_*` hooks must never swallow/suppress SUT errors (`contextlib.suppress` or returning `None` on error breaks `.violating(...)` by triggering `assert ... is not None`); if an interface pre-fetch calls a raising hook before `inner_<method>`, blame `pretense/<iface>_pretense.py` rather than suppressing in `*_impl_pretense.py`.
  - Operational exceptions (`*Exception`) use `require_env(..., ExpectedException)` + `@test_only` guards (`pretense/<iface>_pretense.py`), optional `with whenRaised(ExpectedException):` post-exception assertions, delegated `sut(...)` (`pretense/<name>_pretense.py`), and terminal `self.checked.violating(ExpectedException).<method>(...)`. NEVER ask `<Iface>StateMachine` or `<Iface>FakeStateMachine` `inner_*` methods to `raise` exceptions (`PRE_LINT_NO_RAISE` prohibits `raise` in state machines; `require_env(...)` raises `ExpectedException` automatically in fake mode).
  - Contracted precondition errors (`*Error`) use `require`/`require_arg(..., error=ExpectedError)` and terminal `self.checked.violating(ExpectedError).<method>(...)` (never `raises()` or `assertRaises`; **post-`*Error` invariants are strictly forbidden** — post-error state is undefined even if `low/*.pyi` mentions "unchanged").
  - **Single-fault rule**: `*Error` and `*Exception` must NEVER fail simultaneously in a test (there is no precedence between them). Blame `pretense/<name>_pretense.py` for any test that combines a precondition `*Error` violation with an operational `require_env` `*Exception` fault.
  - Uncontracted caller preconditions (no `*Error`) define undefined behavior; blame `pretense/<name>_pretense.py` if tests assert behavior on them.
- [ ] Multi-trace / multi-culprit handling: audit strictly the shortest failure trace per failing test case; when distinct tests or culprits fail independently, call `bin/blame` once per culprit/defect (calls append to the staging buffer) before `bin/submit`
<!-- if experiment:edge_cases -->
- [ ] Edge-case removal attribution: when a failing Pretense test stems from an invalid, uncontracted, or contradictory edge case in `doc/<name>.md`, `bin/blame doc/<name>.md` to suggest removing that edge case
<!-- endif -->
- [ ] Timeouts (SIGTERM / exit 124 / 143): inspect stack traces for runaway loops or unbounded integer domains (`valid` / `require_arg`); concluding with `bin/fail` on a test timeout is prohibited

## Lint checks

- [ ] Applies to implementation modules with a companion pretense test suite
- [ ] Verified target files (`lib/<name>.py` and `pretense/<name>_pretense.py`) carry `PRETENSE_QA_AUDIT` metadata upon completion

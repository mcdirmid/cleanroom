# Guide: Test Specification QA Auditor

## Summary

`test_spec_qa` performs **Stage 2** semantic verification on `tests/<unit>_test.py` against `low/<unit>.pyi`, gating `qa` and `coverage`. Stage 1 (`test_lint`) checks static syntax, types, and prohibition of `[slug:...]` tags in `tests/`; Stage 2 prevents missing requirement coverage, overly narrow test scenarios, and weak or tautological assertions by auditing test methods against `low/<unit>.pyi`.

Unlike `qa` (which flags overspecified checks when tests fail at runtime), `test_spec_qa` enforces **directional asymmetry**: **broaden** overly narrow test inputs and scenarios so the valid domain and equivalence classes permitted by `low/<unit>.pyi` are exercised (including `0`, negatives, empty and multi-item collections when contracted), and **strengthen** weak or tautological assertions so every clause of every contracted requirement is genuinely verified.

> META: "The Test Specification QA Auditor verifies that every contracted requirement in `low/<unit>.pyi` (invariants, checked preconditions, conditional postconditions, and operational exceptions) is strictly covered and asserted in `tests/<unit>_test.py`, ensures test inputs are not overly narrow, and ensures assertions are strong and unhedged. `low/*.pyi` (including `GROUNDING:` and imported interface contracts) is the sole normative source for this role; empty `lib/*.py` directories or stub implementations are expected workspace projections."

## Audit workflow and semantic checks

- [ ] Run `bin/get_work` to list ready `tests/<unit>_test.py` targets (`auto_submit = false`; `bin/check_files` prints `[NOT_AVAILABLE]` because no mechanistic verification is provided or needed for this pure semantic role)
- [ ] Read only the target `tests/<unit>_test.py` and `low/<unit>.pyi` (plus imported interface `low/*.pyi` contracts when auditing collaborator wiring)
- [ ] Scope audit using `CHANGES:` since `TEST_REQ_AUDIT` (`[Lines: ...]`, `[Scope: ...]`); if `TEST_REQ_AUDIT` is absent (`[UNAUDITED]`), audit every contracted requirement in `low/<unit>.pyi` against `tests/<unit>_test.py`
- [ ] **Contract precedence**: `low/<iface>.pyi` typed `PRECONDITIONS:`/`POSTCONDITIONS:`/`INVARIANTS:` > `low/*_impl.pyi` `GROUNDING:` prose > branch coverage; enforce `low/*.pyi` contracts unconditionally
<!-- if experiment:no_slugs_in_tests -->
- [ ] **No slug tags in `tests/`**: `test_lint` / `slug_lint` strictly prohibits `[slug:...]` comments or docstrings in `tests/<unit>_test.py`; map each `[slug:...]` in `low/<unit>.pyi` semantically to `test_*` methods without requesting slug comments in test code (`[slug:...]` remains permitted in `bin/blame` feedback)
<!-- else -->
- [ ] **Inline slug verification**: verify every `[slug:...]` in `low/<unit>.pyi` is genuinely enforced (not merely tagged) by its tagged `test_*` method or assertion (`[slug:...]` is permitted in both `tests/` and `bin/blame` feedback)
<!-- endif -->
<!-- if experiment:edge_cases -->
- [ ] **Edge-case audit (`doc/<unit>.md`)**: verify every edge case in `doc/<unit>.md` is exercised by `tests/<unit>_test.py`, and audit `doc/<unit>.md` for missing contracted edge cases (`bin/blame doc/<unit>.md` to suggest adding missing edge cases)
<!-- endif -->
- [ ] **Requirement coverage and assertion strength**:
  - Verify every `INVARIANTS:`, checked `PRECONDITIONS:` (`WHEN ... MUST raise ...Error`), `POSTCONDITIONS:`, `GROUNDING:` facet, and operational `*Exception` fault has at least one `test_*` method exercising it
  - Reject tautologies (`assertTrue(True)`, `assertEqual(x, x)`, always-succeeding runner/retry mocks), `or`-hedged assertions (`assertTrue(a == x or a == y)` that accept broken outcomes), weak existence-only checks (`assertIsNotNone`) when exact values or state transitions are contracted, omitted negative (`else:`) branches on conditional contracts, and missing invariant checks after mutator calls
  - Never push to weaken assertions unless `low/<unit>.pyi` leaves a semantic choice open (such as tie-breaking order or exact ready-set vs. membership) — accept `assertIn` or subset/superset assertions whenever multiple valid implementations satisfy the contract
- [ ] **Input domain breadth & collaborator fakes**:
  - Push to broaden test inputs when tests only exercise a single trivial happy-path value while `low/<unit>.pyi` contracts edge cases (`0`, negative numbers, empty collections, multi-item collections, boundary constants) or distinct outcomes
  - Verify `@fake(Protocol)` collaborators faithfully implement contracted interface semantics without artificially restricting valid domain inputs or silently swallowing failures when error propagation is contracted
  - Verify failing callables or mocks are actually wired into the SUT when testing error policies or failure transitions
- [ ] **Checked vs. uncontracted preconditions**:
  - Checked preconditions (`PRECONDITIONS: - WHEN ... MUST raise ...Error`) must be tested using `with self.assertRaises(ExpectedError):` with a **single-fault** setup (never violating two independent preconditions simultaneously while asserting one specific error; if a multi-fault call is made, only assert a contracted tuple/base error such as `with self.assertRaises((ErrA, ErrB)):` or `BaseError`) and without asserting graceful returns or post-error state
  - Uncontracted preconditions (without an `Error`) and `@test_only` queries define no error contracts; never request error-path tests for uncontracted invalid inputs, `@test_only` methods, non-concerns, or private helper methods
- [ ] Blame routing:
  - `bin/blame tests/<unit>_test.py "..."` appends to the staging buffer; `bin/submit <target_file>` commits all staged blame (or stamps `TEST_REQ_AUDIT` when clean)
  - Batch all distinct findings for `tests/<unit>_test.py` in one round; audit executable test code against `low/*.pyi` only (ignore author comments and `# CHANGE` rationale as non-normative); escalate ambiguous, underspecified, untestable, or contradictory `low/<unit>.pyi` contracts via `bin/fail <low_file> "..."`

<!-- if experiment:structured_blame -->

- [ ] Structured blame format (mandatory under `structured_blame`):
  `bin/blame <culprit_file> "[slug:<spec.slug>] Violation: <noun phrase> Facet: <noun phrase> Lines: <range> Witness: <key_value_pairs>"`
  (or `[viol:<prefix>.<name>]` instead of `Violation:`; never combine both).
  - Canonical `Violation:` phrases: `Violation: missing requirement coverage`, `Violation: overly narrow input domain` (`[viol:pre.narrow_domain]`), `Violation: weakened postcondition` (`[viol:post.weakened_assertion]`), `Violation: tautological assertion`, `Violation: missing negative branch`, `Violation: contradictory test expectation`.
  - `Facet:`: Domain noun phrase (max 8 words, max 120 chars; action/modal verbs `check`, `fix`, `change`, `update`, `delete`, `remove`, `add`, `assert`, `set`, `use`, `make`, `ensure`, `replace`, `modify`, `block`, `should`, `must`, `cannot`, `need` are forbidden).
  - `Lines:` (optional); `Witness:` literal `key=value` pairs; `Detail:` (optional, <= 1 sentence, max 240 chars).

<!-- endif -->

## Lint checks

- [ ] Applies to `implementation` components with `tests/<unit>_test.py`
- [ ] Clean targets receive `TEST_REQ_AUDIT` metadata upon `bin/submit`

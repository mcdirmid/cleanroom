# Guide: Pretense Coverage Arbiter

## Summary

Pretense Coverage evaluates statement coverage and contract completeness for `lib/<name>.py` (or `lib/<name>_impl.py`) against `pretense/<name>_pretense.py` without editing code files. Under `uv run pretense --cov` (without `--no-fuzz`), coverage aggregates deterministic scenarios in `Test<Impl>Real` and Hypothesis fuzzing (`<Impl>FuzzTest`). Contracted preconditions (`PRECONDITIONS: - WHEN ... MUST raise ...Error`) are exercised via terminal `self.checked.violating(ExpectedError).<method>(...)`; uncontracted preconditions without `*Error` define undefined behavior and are quarantined in `lib` via `with unreachable:` / `unreachable()`.

When `bin/check_files <target_file>` passes at 100% coverage and all contracted postconditions are exercised, `bin/get_work` auto-submits with `PRETENSE_COVERAGE_AUDIT`. On deficits, stage blame for all uncovered spans/facets in one round via `bin/blame <culprit_file> "<critique>"` and commit via `bin/submit <target_file>`: blame `pretense/<name>_pretense.py` for missing scenarios/postconditions, `pretense/<iface>_pretense.py` only when overly strict interface preconditions or fake behavior block reaching a branch, and `lib/<name>.py` strictly for provably unreachable branches (`with unreachable:` / `unreachable()`).

> META: "The pretense coverage arbiter attributes uncovered lines to missing specification requirements or caller assumptions without modifying code files directly."

## Deficit diagnosis and blame feedback

- [ ] All code files are read-only; inspect uncovered lines in `lib/<name>.py` with line numbers before attributing blame
- [ ] Multi-span staging: stage `bin/blame` for **all** distinct uncovered spans/facets in the same round (deduplicating near-identical witnesses) rather than 1–2 per round; never blame both `pretense` and `lib` for the same span
- [ ] Contract postcondition audit: even at 100% line coverage, if an explicit postcondition or grammar construct in `low/<name>.pyi` is unexercised, blame `pretense/<name>_impl_pretense.py`
- [ ] Anti-contamination & non-prescriptive blame: feedback to `pretense` never cites `lib` file names, `lib` line numbers in prose, private helpers, or test code; feedback to `lib` reports only unreachable branches under `low/<name>.pyi` (functional bugs belong to `pretense_qa`)
- [ ] Reachability decision protocol:
  - Operational algorithm branches (deduplication, loop guards, lookups), contracted postconditions, and contracted `*Error` branches (via terminal `.violating(ExpectedError)` without post-error assertions) are reachable — blame `pretense/<name>_pretense.py` (`*_impl_pretense.py` `Test<Impl>Real` for `*Error` `.violating(...)` scenarios; never blame `*_pretense.py` `Test<Iface>Fake` for missing `*Error` coverage since `.violating(...)` is forbidden in interface modules) with the missing structural/scenario facet (e.g., `Facet: diamond graph reconvergence`, `Violation: unexercised precondition error`) rather than blaming `lib`
  - Blame `pretense/<iface>_pretense.py` only when overly strict `require`/`require_arg`/`valid` gates or restrictive fake behavior/seeding block reaching a contracted branch (**contract precedence**: `low/<iface>.pyi` > `GROUNDING:` > runtime > coverage — never demand coverage of a branch that violates `low/<iface>.pyi`; blame `lib` for `unreachable()` or removal instead)
  - **Shadowed / `.violating(...)` reachability rule**: `.violating(ExpectedError)` bypasses interface `require_arg` gates so contracted error branches in `lib` *are* reachable, **unless** the interface transition pre-fetches through a raising `inner_*` lookup before delegating; never ask `*_impl_pretense.py` to swallow exceptions in `inner_*` hooks (which breaks `pretense_qa` `.violating(...)` witnesses). When a duplicate guard in `lib` is shadowed by an upfront interface hook (or provably unreachable under `low/<name>.pyi`), blame `lib/<name>.py` immediately on round 1 for `with unreachable:` / `unreachable()`.
  - Blame `lib/<name>.py` immediately (without a wasted pretense round) when a branch is **provably** unreachable under `low/<name>.pyi` invariants/preconditions (including uncontracted UB / impossible defensive branches), depends solely on unspecified internal `set`/dict traversal order rather than observable input behavior, is a microsecond thread-interleaving race-window guard unobservable under `threading.Event`-synchronized scenarios, or remains unreachable after one pretense blame round; instruct `lib` to place `with unreachable:` / `unreachable()` **inside the impossible branch** (`with unreachable:` / `unreachable()` blocks are already coverage-exempt; never delete safety/deadlock guards or wrap an `if` header).
- [ ] Unyielding deficit rule: when an uncovered span persists after a prior round, refine the diagnosis instead of repeating identical blame
- [ ] Test pass fidelity: when 0 tests fail and only coverage is below threshold, never claim tests are failing; if 100% coverage is impossible without violating contracts, invoke `bin/fail`

<!-- if experiment:structured_blame -->

- [ ] Structured blame format (mandatory under `structured_blame`):
  `bin/blame <culprit_file> "[slug:<spec.slug>] Violation: <noun phrase> Facet: <noun phrase> Lines: <range> Witness: <key_value_pairs>"`
  (or `[viol:<prefix>.<name>]` instead of `Violation:`; never combine both).
  - `[slug:<id>]`: Must match a slug declared in `low/*.pyi`.
  - `Violation:`: Canonical phrases include `Violation: unexercised precondition error`, `Violation: unexercised postcondition`, `Violation: state transition starvation`, `Violation: collaborator seeding deficit`, `Violation: unreachable logic` (max 8 words, max 120 chars, no action verbs).
  - `Facet:`: Domain noun phrase (max 8 words, max 120 chars); action/modal verbs (`check`, `fix`, `change`, `update`, `delete`, `remove`, `add`, `assert`, `set`, `use`, `make`, `ensure`, `replace`, `modify`, `block`, `should`, `must`, `cannot`, `need`) are strictly forbidden.
  - `Lines:` (optional): Culprit line span in the blamed file (never cite line numbers of `lib/<name>.py` when blaming `pretense/<name>_pretense.py`; in `Detail:`, clarify whether a facet needs a fixed scenario in `Test<Impl>Real` or a provider/domain update in `pretense/<iface>_pretense.py`).
  - `Witness:`: Literal `key=value` pairs (max 250 chars; include a reproducing input for missing error branches; no line numbers or prose).
  - `Detail:` (optional): At most one concise sentence (max 240 chars) without foreign file paths.

<!-- else -->

- [ ] Critique format is strictly a single paragraph with zero newline characters or list formatting

<!-- endif -->

## Lint checks

- [ ] Applies to implementation modules with a companion pretense test suite (excluding pure interfaces)
- [ ] Pretense test files pass `pretense_lint` with zero private member access or reflection on target classes
- [ ] Verified target files carry `PRETENSE_COVERAGE_AUDIT` metadata upon completion

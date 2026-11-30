# pretense_impl implementation component

implements: pretense

## Purpose

The pretense_impl implementation component realizes the state machine compiler, diagnostic tracer, fake adapter proxy, execution watchdog, and test runner for the pretense engine.

Executing stateful test suites against neural implementations requires robust test case synthesis, minimal counterexample shrinking, and failsafe execution bounds. Without automatic shrinking and active step tracing, developers and models struggle to debug complex multi-step failures. Without execution watchdogs, unbounded loops or blocking operations hang test runners indefinitely. This component bridges abstract state models to property-based test engines, synthesizes reproducible unit test files from minimized counterexamples, and guarantees execution termination through signal-based watchdogs.

**Out of scope:** Static type checking, code generation templates, and language server protocols; these are handled by other components.

## Types and Behavior

The *pretense engine realization* implements the pretense engine service on the system tier.

A *state machine compiler* translates declarative linear state machine specifications into executable property-based test suites and in-memory test doubles via abstract syntax tree analysis. The compiler translates each declared state transition on a state machine through specialized AST traversal phases:

- A *fuzz compiler* compiles linear transitions into stateful property rules, converting state requirement assertions into test generation assumption guards, linear argument requirements and optional `valid`/`invalid` candidate generators into ordered property generator strategies, wrapped calls into target method invocations and return or exception validations, postcondition assertions into invariant verifications, and state updates into reference model transitions; for transitions declaring contracted `error` preconditions or argument requirements, the compiler additionally emits terminal contract-violation rules that isolate and invalidate one fault requirement at a time (evaluating all other requirements using explicit `(not B) or C` gating where needed, and drawing invalid candidates from `invalid` generators or temporal/spatial buffer candidates), invoke the system under test, assert the contracted error is raised, and terminate the run; when `sut_factory` is a callable, the compiled test case auto-registers imported `*_impl` and `*_asm` modules from `sut_factory`'s module globals into `get_default_registry()` before invoking `sut_factory()` so collaborator singletons are available without manual boilerplate.

- A *strategy validator* verifies argument existence preconditions against candidate states before execution, catching empty domain selections.

- A *fake synthesizer* extracts argument validation and model state updates from transition methods, removing wrapped target calls and postconditions to construct pure in-memory test doubles.

When a postcondition or invariant fails during property search, the compiler shrinks the failure sequence to a minimal sequence of trace steps and formats an *active step diagnostic* detailing the active transition, input arguments, and current state snapshot, including whether the transition was configured expecting an exception or a return value when the system under test produces an outcome rejected by the transition's return recognizer. Unexpected frozen-dataclass exceptions escaping compiled property-fuzzing rules are wrapped in a mutable specification error preserving the original exception type and message so property-based test engines can attach tracebacks and notes without raising `FrozenInstanceError`.

A *unit test synthesizer* generates a standalone, reproducible Python test function from a shrunken counterexample sequence. The synthesized test instantiates the system under test, applies each step in sequence with literal arguments, and verifies that the failure reproduces deterministically.

A *watchdog monitor* oversees test execution using a dual-layer timeout mechanism. The monitor resolves its timeout bound dynamically from environment variables, defaulting to 45 seconds or clamping within parent verification timeouts with a safety grace window when outer bounds are detected, and tracks any remaining parent verification suite budget across multi-target runs so each target's effective watchdog fires before the outer verification process is killed. A software timer emits a warning before expiration, dumping active step diagnostics and thread stack traces to standard error, and interrupts the main thread to signal test engines to format minimal counterexamples. Concurrently, a system-level fault handler registers an abrupt termination alarm (and a `SIGUSR1` stack-dump handler when supported) that interrupts blocking system calls or infinite loops, exiting with a non-zero status code to prevent test runner hangs.

A *test runner coordinator* scans target directories for state machine test files, rejecting loading errors or missing test targets with diagnostics and a non-zero exit status code rather than reporting success. The coordinator executes test cases within configured execution phases, verifies statement coverage thresholds against the corresponding implementation modules under test (excluding abstract interface stubs) or against the interface pretense file itself (and no other file) when evaluating pure interface pretense modules, measures statement coverage across both deterministic scenario test methods and Hypothesis property fuzzing during coverage evaluation (suppressing property fuzzing only when an explicit `--no-fuzz` argument is provided) while keeping fuzzing enabled for interface pretense coverage and QA verification, formats and reports failure and error details across executed test methods in failing test targets to prevent defect masking while stripping noisy Hypothesis `Draw N:` lines and prioritizing the shortest failure traceback when multiple failures or an exception group occurs to isolate the minimal reproduction without context exhaustion, formats auditor guidance reminders upon test failures and coverage deficits directing the agent to formulate blame feedback strictly in terms of how the blamed file is not compliant with the common source of truth specification, permitting line numbers only within the blamed file while strictly forbidding exposing details of other files, and instructing the agent when an uncovered line persists across rounds or after test updates to examine the library implementation closely to determine whether the line is structurally or logically unreachable, and reports aggregated test outcomes through a run result payload, exiting with a non-zero exit status code whenever any test fails, any test target fails to load, zero test targets are executed, or coverage thresholds are not met.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-15T17:42:46Z
LAST_CHANGED: 2026-11-14T09:50:00Z
CHANGE: Measure statement coverage across both deterministic scenario tests and Hypothesis property fuzzing unless --no-fuzz is explicitly requested
SPEC_QA_AUDIT: 2026-10-15T17:42:46Z
-->

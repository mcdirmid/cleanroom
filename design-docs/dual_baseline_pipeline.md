# Dual-Baseline Fused-Role DAG Pipeline (`dual_baseline_pipeline.md`)

## 1. Motivation & Empirical Context

In [`dual_baseline.md`](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/dual_baseline.md), bare dual-baseline synthesis with cross-testing was proposed as a lower-cost alternative to full double-blind role separation. However, empirical `type_link` benchmarks on `deepseek-flash` demonstrated why **bare baselines + cross-testing alone are insufficient**:

1. **Correlated Shallow Coverage**: Even after `deepseek-flash-baseline` (`$0.1279`) and `deepseek-flash-pretense-baseline` (`$0.0922`) were repaired to reach `0 Lib / 0 Test` parity against each other, both still harbored **13–25+ real library defects** exposed by `spec_qa`-audited `gemini-flash` suites (broken `apply_workspace_batch` atomicity, missing ML value restriction, cyclic `TProj` non-rejection, recursive supertrait discharge gaps, and omitted `TypeLinkerImplFuzzTest`).
2. **Value of `edge_cases` + `*_spec_qa`**: Adding test-blind `edge_cases` (`doc/<unit>.md`) and independent `*_spec_qa` auditing forces baseline test suites to exercise the full `low/*.pyi` contract instead of overfitting to a single author's happy path.
3. **Cost Opportunity**: Full role-separated `gemini-flash` runs on `type_link` cost `$4.08–$12.70` across `18–61` rounds, whereas `deepseek-flash` baselines cost `$0.09–$0.13` in `1` round. Composing two fused baseline nodes with `edge_cases`, external `*_spec_qa`, and a `cross_qa` cross-testing auditor captures role-separated rigor at a fraction of the orchestration rounds and cost.

---

## 2. Core Architectural Shift: Fused Roles as Normal DAG Nodes

Currently, [`roles_impl.py`](file:///Users/seanmcdirmid/projects/cleanroom/autofab/parts/workspace/lib/roles_impl.py#L1002-L1021) filters out `fused_roles` from `list_roles()`, confining fused roles (`baseline`, `pretense_baseline`, `combined_baseline`) to standalone single-round CLI execution (`--baseline`). Additionally, [`autofab_roles.toml`](file:///Users/seanmcdirmid/projects/cleanroom/autofab_py/autofab_roles.toml#L327-L346) bundles `test_spec_qa` / `pretense_spec_qa` *inside* the fused baseline, removing independent spec-QA pressure.

To support the `dual_baseline` pipeline, **fused roles must be promoted to first-class normal roles in the DAG**:

1. **Fused Baseline Scope (Local QA + Local Coverage Only)**:
   - A fused baseline role owns both implementation and tests for its slot, executing local verification (`verify_<constituent>`) and enforcing 100% local statement/branch coverage before submitting:
     - `baseline_std`: `["lib", "test", "qa", "coverage"]` (excludes `test_spec_qa`).
     - `baseline_pre`: `["lib", "pretense", "pretense_qa", "pretense_coverage"]` (excludes `pretense_spec_qa`).
     - Or two independent slots of the same or mixed methodologies (`baseline_a`, `baseline_b`).
2. **External `*_spec_qa` Auditing & Feedback Into Fused Roles**:
   - `test_spec_qa` / `pretense_spec_qa` sit **outside** the fused role as normal auditor nodes depending on `low/*.pyi`, `doc/<unit>.md` (`edge_cases`), and the baseline's test artifact.
   - `*_spec_qa` audits assertion strictness, domain breadth, and edge-case coverage, delivering `bin/blame` feedback back into the fused baseline node (waking the fused role to strengthen its tests while keeping local QA + 100% coverage green).
3. **Cross-Testing QA Auditor (`cross_qa`)**:
   - Downstream of both baselines and their respective `*_spec_qa` audits.
   - Executes each baseline's `lib` against the other baseline's test suite (`lib_A` on `tests_B` and `lib_B` on `tests_A`, including Pretense fuzzing), adjudicates failures strictly against `low/*.pyi`, and routes structured `bin/blame` feedback back to the guilty baseline node **without revealing the other baseline's code or tests**.

---

## 3. Pipeline Topology

```
                     ┌────────────────────────┐
                     │       low/*.pyi        │
                     └───────────┬────────────┘
                                 │
                                 ▼
                     ┌────────────────────────┐
                     │  edge_cases (doc/*.md) │ (test-blind)
                     └─────┬────────────┬─────┘
                           │            │
              ┌────────────▼───┐    ┌───▼────────────┐
              │   baseline_a   │    │   baseline_b   │ (fused: lib + test/pretense
              │ (lib_a, test_a)│    │ (lib_b, test_b)│  + local QA + 100% coverage)
              └───────┬────────┘    └────────┬───────┘
                      │   ▲              ▲   │
          tests_a     │   │ blame        │   │     tests_b
                      ▼   │              │   ▼
              ┌───────────┴────┐    ┌────┴───────────┐
              │   spec_qa_a    │    │   spec_qa_b    │ (audits tests vs low/*.pyi
              │ (+ edge_cases) │    │ (+ edge_cases) │  & doc/*.md; bin/blame -> base)
              └───────┬────────┘    └────────┬───────┘
                      │                      │
                      └──────────┬───────────┘
                                 ▼
                     ┌────────────────────────┐
                     │        cross_qa        │ (runs lib_a vs tests_b &
                     │  (Cross-Test Arbiter)  │  lib_b vs tests_a; blame
                     └─────┬────────────┬─────┘  to guilty baseline or
                           │            │        bin/fail low/*.pyi)
                           ▼            ▼
                  blame -> baseline_a / baseline_b
```

---

## 4. Required Runtime & Workspace Extensions

### 4.1 `roles_impl.py` & `autofab_roles.toml`: Composite Role Identity for Fused Roles
Currently, fused roles have no independent DAG identity—`roles_impl.py` excludes `fused_roles` from `list_roles()`, and `work_impl.py` / `dirtiness_impl.py` only track dirtiness and dependencies on the underlying constituent roles (`lib`, `test`, `qa`, `coverage`). That breaks as soon as two fused baseline nodes (`baseline_a`, `baseline_b`) share constituent role types (`lib`, `test`) or act as upstream/feedback targets for downstream auditors.

- **Composite Role Identity**: A fused role must have its own first-class composite `role_name` in the DAG (e.g. `baseline(slot=a)`, `baseline(slot=b)`) with its own `role_deps`, `star_role_deps`, `feedback_role_deps`, workspace directory, and clean/dirty state—so downstream roles (`spec_qa(slot=a)` $\to$ `baseline(slot=a)`, `spec_qa(slot=b)` $\to$ `baseline(slot=b)`, `cross_qa` $\to$ `baseline(slot=a)` & `baseline(slot=b)`) declare edges directly against the composite role rather than colliding on constituent role names.
- **Role Parameterization & Identity**: Roles (both atomic and fused) must support explicit parameters beyond `{unit_dir}` and `{unit_name}` (e.g., `dir`, `filename_suffix`, or `slot`) that:
  - Interpolate into directory and filename patterns (`src_pattern`, `verify_template`), so one role definition can target different directories or filenames (e.g. `{unit_dir}/{slot_dir}/lib/{unit_name}{suffix}.py`).
  - Form part of the role's **DAG identity** (workspace directory, target key, dependency edges, and clean/dirty tracking), so two instantiations of the same role with different parameter bindings are distinct DAG nodes.
- **Parameter Plumbing Through Fused Roles**: A fused role can itself be parameterized and **plumb** its parameters (along with per-constituent overrides) down to its constituent roles (`lib`, `test`, `pretense`, `qa`, `coverage`) as well as its external dependency/feedback edges (`spec_qa(slot=...)` $\leftrightarrow$ `baseline(slot=...)`), avoiding duplicated role definitions in `autofab_roles.toml`.
- **Pipeline Membership**: Allow a pipeline (e.g. `pipeline = "dual_baseline"`) to include composite fused roles in `list_roles()` rather than unconditionally filtering `if not r.fused_roles`.
- **Feedback Target Resolution**: When an external auditor (`spec_qa` or `cross_qa`) calls `bin/blame <constituent_file> "..."`, `work_impl.py` (`compute_role_work_queue`) and `dirtiness_impl.py` must attribute the blame and dirtiness to the owning parameterized composite role (`baseline(slot=a)` or `baseline(slot=b)`), waking it to repair the blamed file and re-run `verify-fused` + `harvest-fused`.
- **No-Spec-QA Fused Variants**: Split `baseline` / `pretense_baseline` definitions (or parameterize `skip_roles`) so `*_spec_qa` can live outside the composite fused cluster as a separate DAG node.

### 4.2 Baseline Slot Isolation (Directories & Cross-Sandbox Regex Rewriting)
Two independent baselines cannot overwrite the same `{unit_dir}/lib/` and `{unit_dir}/tests/` (or `{unit_dir}/pretense/`) paths:
- **Distinct Directories in Both Main & Role Workspaces**: Using role parameters plumbed through the fused baseline node, each baseline instance targets distinct directories in **both** the main workspace and its role workspace (e.g. `{unit_dir}/slots/a/{lib,tests}/` and `{unit_dir}/slots/b/{lib,tests}/`, or `{unit_dir}/{lib_dir}/` and `{unit_dir}/{test_dir}/`), requiring zero path-remapping in `provision_impl.py` or `sync_impl.py`.
- **Cross-Baseline Information Embargo**:
  - `baseline(slot=a)` workspace mounts only `low/*.pyi`, `doc/*.md`, and slot `a`.
  - `baseline(slot=b)` workspace mounts only `low/*.pyi`, `doc/*.md`, and slot `b`.
  - `spec_qa(slot=a)` / `spec_qa(slot=b)` see only their own slot's tests, `low/*.pyi`, and `doc/*.md`.
  - Only `cross_qa` mounts both slots read-only and uses regex-based import rewriting in ephemeral evaluation sandboxes (matching `bin/run_cross_tests.py`) to cross `lib_b` into `tests_a` and `lib_a` into `tests_b`.

### 4.3 `cross_qa` Auditor Semantics, Escalation & Circuit Breaker
- **Verification (`bin/check_files`)**: Copies each pair (`lib_a` + `tests_b` and `lib_b` + `tests_a`, including `pretense --fuzz` when applicable) into ephemeral temp sandboxes with regex-rewritten imports, executes `pyright` and `pytest` / `pretense`, and maps failures back to canonical slot paths.
- **Adjudication**:
  - **Library Defect (`Lib`)**: Blame the failing baseline's `lib` file using structured `bin/blame` (`[slug:...]`, `Violation:`, `Facet:`, `Witness:`) describing **only** the `low/*.pyi` contract violation and failing input/output witness — strictly forbidding any mention of the other baseline's test names, file paths, or implementation details.
  - **Test Defect (`Test`)**: Blame the failing baseline's test file for uncontracted assertions, invalid fixture assumptions, or over-constrained single-error checks on multi-fault inputs.
  - **Specification Defect (`bin/fail`)**: Invoke `bin/fail <low_file> "..."` if the divergence exposes an ambiguous, underspecified, or contradictory contract in `low/*.pyi` rather than guessing blame.
  - **Edge-Case Defect**: `bin/blame doc/<unit>.md` if a cross-test failure stems from an invalid or contradictory edge case.
- **No-Progress Circuit Breaker**: Track `(cross_qa_round, failing_signature)` across rounds; if `cross_qa` fails to reduce/change failures across consecutive rounds, trigger the impasse circuit breaker rather than looping indefinitely.

### 4.4 Model Configuration & Benchmark Harvesting
- **CLI-Configured Models Only**: Models are always configured on the command line (using the same model across each baseline slot); roles never hardcode models or fall back to default role models.
- **Benchmark Harvesting**: Upon clean convergence, both baselines (`a` and `b`) have passed both test suites with equal cross-verified correctness; `benchmark_impl.py` harvests both baselines into the results directory for completeness.

### 4.5 Dual Test/Pretense Variant (`pipeline = "dual_test_pretense"`)
- **CLI Flags**: `--method dual_test_pretense` (aliases `--dual-test-pretense` / `--dual_test_pretense`).
- **Topology**: Slot A reuses `dual_baseline_a` (`lib_a`/`tests_a`) + `dual_spec_qa_a` (`TEST_REQ_AUDIT`); Slot B runs `dual_pretense_baseline` (`lib_b`/`pretense_b`) + `dual_pretense_spec_qa` (`PRE_REQ_AUDIT`). Both feed into `cross_qa_tp`, which executes `tests_a` on `lib_b` and `pretense_b` on `lib_a` in ephemeral sandboxes via `cross_qa_verify.py`.

---

## 5. Expected Trade-offs

- **Expected Cost vs. Rigor**: Combining two `deepseek-flash` baselines (`~$0.10–$0.13` each) with `edge_cases`, external `*_spec_qa`, and `1–2` `cross_qa` repair rounds targets **< `$1.00` per unit** while eliminating both correlated shallow coverage and intra-run `lib`/`test` ping-pong.
- **Minimal Runtime Churn**: Keeping slot directories distinct in both main and role workspaces, routing blame via composite node IDs, and reusing regex import rewriting in `cross_qa` avoids invasive workspace projection or import-hook changes.

---

## 6. TODO / Next Refinements

- [x] **Split `cross_qa` into `cross_qa_a` and `cross_qa_b`**:
  - Parameterize `cross_qa` (and `cross_qa_tp`) into two parallel instances (`instances.a` and `instances.b`):
    - **`cross_qa_a` / `cross_qa_tp_a`**: tests `lib_a` against `tests_b` / `pretense_b` (distinct audit tag `CROSS_QA_A_AUDIT`).
    - **`cross_qa_b` / `cross_qa_tp_b`**: tests `lib_b` against `tests_a` (distinct audit tag `CROSS_QA_B_AUDIT`).
  - Added single-pair 5-arg mode to `autofab_py/support/lib/cross_qa_verify.py` (`<unit_dir> <unit_name> <target_lib> <foreign_test> <foreign_lib>`).
  - Divide failure volume per worker (especially on larger units like `type_link`), reduce triage context, and run both directions concurrently in the same wave while preserving symmetric blame capability onto either baseline's `lib`/`test`/`pretense` files or `doc/*.md` / `low/*.pyi`.

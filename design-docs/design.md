# Autofab System Architecture & Technical Design

> **Authoritative Technical Design Document**  
> This document provides the comprehensive technical design and architectural specifications for the Autofab system. It condenses and synthesizes the engineering designs for execution paradigms, double-blind physical workspaces, in-band metadata, logless auditor roles, specification grounding, packaging, and multi-harness telemetry.
>
> *(Note: Operational tracking, completed milestones, and forward development tasks are maintained in [`todo.md`](file:///Users/seanmcdirmid/projects/autofab/design-docs/todo.md). Academic research formulations and the formal specification calculus are in [`paper_submission_design_doc.md`](file:///Users/seanmcdirmid/projects/autofab/design-docs/paper_submission_design_doc.md) and [`grounded_specification_language_and_neural_compilation.md`](file:///Users/seanmcdirmid/projects/autofab/design-docs/grounded_specification_language_and_neural_compilation.md)).*

---

## Table of Contents

1. [System Overview & Architectural Philosophy](#1-system-overview--architectural-philosophy)
   - [Core Invariants](#core-invariants)
   - [The 5-Stage Transformation Pipeline](#the-5-stage-transformation-pipeline)
   - [Modular Package Decomposition (`autofab/parts/*`)](#modular-package-decomposition-autofabparts)
2. [Execution Paradigms & Isolation Architecture](#2-execution-paradigms--isolation-architecture)
   - [Paradigm Comparison Matrix](#paradigm-comparison-matrix)
   - [Option 4: Subagent-Driven Workspaces with Zero-Execution Coordinator (Primary)](#option-4-subagent-driven-workspaces-with-zero-execution-coordinator-primary)
   - [Multi-Wave Orchestration, Wave Barriers & Blame Defect Propagation](#multi-wave-orchestration-wave-barriers--blame-defect-propagation)
   - [Process Interruption & Cancellation Sandbox Cleanup](#process-interruption--cancellation-sandbox-cleanup)
   - [Verification Timeout & Inner Watchdog Coordination](#verification-timeout--inner-watchdog-coordination)
   - [Option 3: Subagentless Interactive Workspaces](#option-3-subagentless-interactive-workspaces)
   - [Option 1: Custom In-Process Headless Loop](#option-1-custom-in-process-headless-loop)
3. [Historical Post-Mortems & Decommissioned Systems](#3-historical-post-mortems--decommissioned-systems)
   - [Option 2 Post-Mortem: Why In-Tree FastMCP Subagents Failed](#option-2-post-mortem-why-in-tree-fastmcp-subagents-failed)
   - [Goose Harness Post-Mortem: Why Goose Was Decommissioned](#goose-harness-post-mortem-why-goose-was-decommissioned)
4. [Logless State & In-Band Source Metadata Specification](#4-logless-state--in-band-source-metadata-specification)
   - [The Logless State Invariant](#the-logless-state-invariant)
   - [Header Syntax & Field Schema](#header-syntax--field-schema)
   - [Sanitization & Hashing Algorithm](#sanitization--hashing-algorithm)
   - [Star-Dependency Cascades & Forward Dirtiness Evaluation](#star-dependency-cascades--forward-dirtiness-evaluation)
5. [Auditor Roles, Attestation & Feedback Architecture](#5-auditor-roles-attestation--feedback-architecture)
   - [Auditor Roles as First-Class Certifiers](#auditor-roles-as-first-class-certifiers)
   - [Resolving the "0-Byte Paradox" via In-Band Attestation](#resolving-the-0-byte-paradox-via-in-band-attestation)
   - [Auditor Dirtiness Evaluation](#auditor-dirtiness-evaluation)
   - [Feedback Injection & Context Budget Protection](#feedback-injection--context-budget-protection)
6. [Specification Grounding & Physical Workspace Assembly](#6-specification-grounding--physical-workspace-assembly)
   - [The Formal Grounding Invariant](#the-formal-grounding-invariant)
   - [Physical Workspace Provisioning & Permission Masking](#physical-workspace-provisioning--permission-masking)
   - [Minimal Hermetic Role Workspace Provisioning & Clutter Eradication](#minimal-hermetic-role-workspace-provisioning--clutter-eradication)
   - [Retirement of Legacy Build Artifacts](#retirement-of-legacy-build-artifacts)
7. [Packaging, Distribution & CLI Execution Architecture](#7-packaging-distribution--cli-execution-architecture)
   - [Native Python Packaging (`pyproject.toml` + `uv`)](#native-python-packaging-pyprojecttoml--uv)
   - [Dynamic Workspace Root Derivation](#dynamic-workspace-root-derivation)
   - [Ephemeral Zero-Install Distribution (`uvx`)](#ephemeral-zero-install-distribution-uvx)
   - [Unified CLI Command Architecture](#unified-cli-command-architecture)
8. [Multi-Harness Telemetry & Desktop Integration](#8-multi-harness-telemetry--desktop-integration)
   - [DeepSeek Harness (`dsh`), Telemetry & Cordis Shell](#deepseek-harness-dsh-telemetry--cordis-shell)
   - [Google Antigravity Integration, Native Desktop IPC (`agentapi`) & Rate Economics](#google-antigravity-integration-native-desktop-ipc-agentapi--rate-economics)

---

## 1. System Overview & Architectural Philosophy

Autofab is a literate, specification-driven neural compilation and software engineering framework. It guarantees that software produced by autonomous AI agents is mathematically verifiable, grounded in formal contracts, and free from hallucinations, context poisoning, and accidental implementation drift.

### Core Invariants

1. **Mandatory Specification-First (HLS-First)**:  
   No code or test is authored directly. Every capability, data type, state machine transition, and invariant originates in literate High-Level Specifications (`high/*.md`) and cascades deterministically downstream:
   $$\text{HLS} \longrightarrow \text{Planning} \longrightarrow \text{Scenarios} \land \text{Low} \longrightarrow \text{Spec QA} \longrightarrow \text{Lib} \land \text{Tests} \longrightarrow \text{QA} \land \text{Coverage}$$
   Every defect discovered in implementation or testing is treated as a defect in specification. Stealth edits to `lib/*.py` or `tests/*_test.py` are strictly blocked.

2. **Physical Double-Blind Isolation via Operating System Filesystem Controls**:  
   Prompt agreements and software interceptors fail under autonomous agent execution. Autofab enforces double-blind isolation physically using OS-level filesystem permissions (`chmod 444`) and isolated sibling directories. Implementation authors are physically denied access to test code, and test authors are physically denied access to implementation code.

3. **Logless State via In-Band Source Metadata**:  
   External state databases, SQLite registries, and sidecar textproto files create synchronization drift and concurrency corruption. Autofab embeds all state (Git commit hashes, content hashes, auditor attestations, and failure feedback) directly into managed source files as in-band comment headers.

4. **Zero-Execution Multi-Agent Coordination**:  
   The top-level coordinator agent never executes code, never views source files, and never runs tests. Its sole purpose is calculating the directed acyclic graph (DAG) of dirty nodes, grouping unblocked nodes into parallel execution waves, provisioning physical sibling workspaces, and dispatching workspace-bound worker subagents.

---

### The 5-Stage Transformation Pipeline

```
       ┌────────────────────────────────────────────────────────┐
       │             High-Level Specification (HLS)             │
       │                   (high/*.md)                          │
       │  Literate architectural prose, italic semantic markers │
       └───────────────────────────┬────────────────────────────┘
                                   │
                                   ▼
       ┌────────────────────────────────────────────────────────┐
       │                 Planning Specification                 │
       │                 (planning/*.md)                        │
       │  Factored contracts, citation slugs, epistemic reach   │
       └───────────────────────────┬────────────────────────────┘
                                   │
                  ┌────────────────┴────────────────┐
                  ▼                                 ▼
       ┌─────────────────────┐           ┌──────────────────────┐
       │ Concrete Scenarios  │           │ Low-Level Spec (AST) │
       │  (scenarios/*.md)   │           │    (low/*.pyi)       │
       │ Step-by-step traces │           │ Typed Python stubs,  │
       │ of caller journeys  │           │ DbC, GROUNDING doc   │
       └──────────┬──────────┘           └──────────┬───────────┘
                  │                                 │
                  │        ┌──────────────┐         │
                  └───────►│   Spec QA    │◄────────┘
                           │   Auditor    │
                           └──────┬───────┘
                                  │
                  ┌───────────────┴───────────────┐
                  ▼                               ▼
       ┌─────────────────────┐           ┌──────────────────────┐
       │   Unit Tests        │           │    Library Code      │
       │ (tests/*_test.py)   │           │     (lib/*.py)       │
       │ Verbatim contract   │           │ Production runtime,  │
       │ assertions          │           │ no test access       │
       └──────────┬──────────┘           └──────────┬───────────┘
                  │                                 │
                  │        ┌──────────────┐         │
                  └───────►│  QA Arbiter  │◄────────┘
                           │  & Coverage  │
                           └──────────────┘
```

---

### Modular Package Decomposition (`autofab/parts/*`)

Autofab is decomposed into single-responsibility, decoupled Python packages under `autofab/parts/`:

| Package Path | Core Responsibility | Key Components |
| :--- | :--- | :--- |
| **`parts/tools`** | Deterministic language-agnostic verification engines | `tool_runner.py`, `tool_coverage.py`, `tool_linter.py` |
| **`parts/storage`** | In-band metadata persistence, hashing & DAG dirtiness | `src_metadata.py`, `manifest_ext.py`, `hash_util.py` |
| **`parts/workspace`** | Physical sibling sandboxes & OS `chmod 444` permission masking | `workspace_factory.py`, `workspace_clean.py` |
| **`parts/subagent`** | Multi-agent wave scheduler & worker life-cycle manager | `subagent_coordinator.py`, `subagent_worker.py` |
| **`parts/control`** | CLI suite, target resolution, and methodology discovery | `autofab_cli.py`, `target_resolver.py` |
| **`parts/loop`** | In-process autonomous agent execution loop (Option 1) | `loop_driver.py`, `loop_cleaner.py`, `loop_guard.py` |
| **`parts/dsh`** | DeepSeek Harness (`dsh`) integration, telemetry daemon | `dsh_telemetry.py`, `dsh_harness_impl.py`, Cordis overlay |
| **`parts/antigravity`** | Google Antigravity coordinator & subagent directives | `antigravity_harness_impl.py`, agent configurations |
| **`parts/openai`** | Direct OpenAI/Gemini REST API client for headless loops | `openai_client.py` |
| **`parts/systems`** | Platform detection, POSIX permissions, subprocess runners | `sys_util.py`, `shell_runner.py` |
| **`parts/uv`** | Isolated virtual environment management via `uv` | `uv_runner.py` |

---

## 2. Execution Paradigms & Isolation Architecture

Autofab defines three active operational paradigms, each tailored to distinct execution environments:

### Paradigm Comparison Matrix

| Architectural Feature | Option 1: Custom Loop (`--harness loop`) | Option 3: Subagentless Workspaces | Option 4: Subagent-Driven Workspaces (Primary) | Option 2: In-Tree FastMCP Subagents (*Archived*) |
| :--- | :--- | :--- | :--- | :--- |
| **Execution Mode** | Headless in-process Python loop | Interactive developer CLI / IDE round | Autonomous multi-agent wave coordinator | Multi-subagent hierarchy in single working dir |
| **Supervisor Role** | Algorithmic Python loop driver | Human developer or IDE agent | Zero-execution coordinator subagent | Subagent coordinator with file edit permissions |
| **Isolation Mechanism** | Ephemeral in-process state | Sibling directories with `chmod 444` mounts | Sibling directories with `chmod 444` mounts | Software lifecycle hooks (`autofab_sandbox_hook.py`) |
| **Double-Blind Safety** | Procedural tool-masking | Physical OS filesystem enforcement | Physical OS filesystem enforcement | Software prompt rules (Repeatedly bypassed) |
| **Target Harness** | Any OpenAI/Gemini-compatible endpoint | Google Antigravity, Cursor, VS Code, CLI | Google Antigravity, DeepSeek Harness (`dsh`) | Antigravity FastMCP tool server |
| **Token Consumption** | Low (Minimal prompt overhead) | Very Low (Zero supervisor overhead) | Low (Scoped worker contexts, parallel waves) | Catastrophic (1.5M+ tokens/run; rate-limit burst) |
| **Production Status** | **Active & Production** | **Active & Production** | **Active & Production (Primary)** | **Failed & Permanently Archived** |

---

### Option 4: Subagent-Driven Workspaces with Zero-Execution Coordinator (Primary)

Option 4 combines the physical isolation of Option 3's sibling workspaces with autonomous multi-agent wave scheduling.

```
                      ┌────────────────────────────────────────┐
                      │      Autofab Coordinator Agent       │
                      │       (Zero-Execution Supervisor)      │
                      └───────────────────┬────────────────────┘
                                          │
                        Calculates Wave 1 │ (Independent Ready Nodes)
                                          ▼
                ┌──────────────────────────────────────────────────┐
                │ Wave 1: Parallel Workspace-Bound Subagents       │
                │                                                  │
                │  ┌────────────────────┐  ┌────────────────────┐  │
                │  │ Subagent: Scope A  │  │ Subagent: Scope B  │  │
                │  │ Role: planning     │  │ Role: planning     │  │
                │  │ Workspace: ws_a_pl │  │ Workspace: ws_b_pl │  │
                │  └─────────┬──────────┘  └─────────┬──────────┘  │
                └────────────┼───────────────────────┼─────────────┘
                             │ Both Nodes Cleaned    │
                             ▼                       ▼
                        Calculates Wave 2 (Downstream Dependents)
                                          │
                ┌─────────────────────────┴────────────────────────┐
                │ Wave 2: Parallel Workspace-Bound Subagents       │
                │                                                  │
                │  ┌────────────────────┐  ┌────────────────────┐  │
                │  │ Subagent: Scope A  │  │ Subagent: Scope A  │  │
                │  │ Role: scenarios    │  │ Role: low          │  │
                │  │ Workspace: ws_a_sc │  │ Workspace: ws_a_lo │  │
                │  └────────────────────┘  └────────────────────┘  │
                └──────────────────────────────────────────────────┘
```

#### The Zero-Execution Coordinator Invariant
The coordinator subagent (`autofab_coordinator`) is granted strictly restricted tool permissions:
- **Stripped Tools**: Denied all file editing tools (`write_to_file`, `replace_file_content`), viewing tools (`view_file`), web searching, and terminal execution except for query commands.
- **Allowed Tools**: `run_command` (restricted to `uv run autofab work-queue`), `send_message`, `invoke_subagent`, and `manage_subagents`.
- **Zero File Custody**: The coordinator never reads source code, runs tests, or touches project files.

#### Wave-Based DAG Scheduling Algorithm
1. Coordinator executes `uv run autofab work-queue <scope>`.
2. Inspects returned topologically sorted list of dirty nodes.
3. Groups all ready nodes (nodes whose upstream dependencies are 100% clean) into **Wave $N$**.
4. Dispatches subagents in parallel, each pinned to its dedicated workspace:
   `Workspace: "inherit"` is prohibited; each worker is pinned to `../autofab_autofab_role_workspaces/<session_id>/<scope>_<role>/`.
5. Awaits wave completion. When all nodes in Wave $N$ report clean, re-evaluates `work-queue` for Wave $N+1$.
6. Terminates when `work-queue` returns empty (all nodes clean).

#### Multi-Wave Orchestration, Wave Barriers & Blame Defect Propagation
Autofab's subagent coordinator (`autofab/parts/subagent/`) orchestrates multi-agent cleaning passes across complex dependency topologies (including deep diamond graphs and star dependencies):

1. **Dynamic Parallel Role Clustering**:
   Ready nodes across decoupled targets or orthogonal roles (such as `lib` and `test` within a component, or across independent parts) cluster dynamically into concurrent waves. Workers execute in parallel inside dedicated physical sandboxes (`../autofab_autofab_role_workspaces/<session>/...`), preventing cross-agent crosstalk or filesystem lock collisions.

2. **Downstream Wave Synchronization Barriers**:
   Downstream auditor and integration roles (such as `spec_qa`, `qa`, and `coverage`) are strictly blocked behind synchronization barriers. No downstream verification role is dispatched until all of its required upstream implementation dependencies have succeeded and stamped their artifacts clean.

3. **Closed-Loop Blame Defect Propagation**:
   When an auditor or worker discovers an upstream specification omission or contract defect, it executes `autofab blame <target>#<role> --upstream=<culprit> --reason="..."`.
   - The blame feedback is prepended directly into the culprit node's in-band metadata header.
   - The DAG dirtiness engine immediately invalidates the culprit node and all transitive downstream dependents.
   - Downstream workers halt execution; the coordinator schedules the culprit node for re-cleaning in the next wave with the critique provided in context.
   - Once the upstream defect is repaired and marked clean, dependent nodes unblock and resume downstream compilation automatically.

4. **Hardware Contention Control & Subagent Concurrency Bounding (`concurrent_subagents`)**:
   To support local single-GPU execution without memory starvation or compute queue contention, model profiles can specify `concurrent_subagents = 1` (default for Tier 1 local offline models, unset/unlimited for cloud APIs, disallowed for Antigravity models). When active, the coordinator restricts concurrent execution to at most one subagent at a time. If multiple candidate roles become unblocked simultaneously, the coordinator schedules the **most recently run role** (MRU) first to maximize prompt cache locality and maintain sequential momentum across feedback cycles.

#### Process Interruption & Cancellation Sandbox Cleanup
To prevent orphan child processes, zombie subagents, and filesystem clutter during user cancellation:
- `SubagentCoordinator.orchestrate` traps interruption signals (`SIGINT`, `SIGTERM`, `KeyboardInterrupt`).
- On signal capture, the coordinator issues immediate cancellation directives (`harness.interrupt_role`) to terminate all active child worker processes.
- All provisioned ephemeral role workspaces in scope (`../autofab_autofab_role_workspaces/<session>/...`) are atomically decommissioned and purged from disk.

#### Verification Timeout & Inner Watchdog Coordination
Outer verification runners (`bin/check_files`) and inner test-suite watchdogs (`pretense`'s `WatchdogMonitor`) must coordinate their timeout budgets so hanging or infinite-looping code under test **always** produces an active-step diagnostic and Python stack trace rather than being silently `SIGKILL`ed:
- **Failure Mode (Outer `SIGKILL` Masking Inner `faulthandler`)**: `bin/check_files` executes the entire `verify_template` shell chain inside a single `subprocess.run(..., timeout=cmd_timeout)`, which sends an immediate `SIGKILL` upon expiration. When `verify_template` chains static checks (`pretense_lint && pyright`) before `pretense` (whose `WatchdogMonitor` arms `faulthandler.dump_traceback_later` **per target**), either static-check latency plus a single target's watchdog or multiple slow targets summing past `cmd_timeout` will trigger outer `SIGKILL` before the inner `faulthandler` alarm fires—leaving the agent with no stack trace.
- **Coordinated Budget Invariant**:
  1. `bin/check_files` (`check_impl.py`) defaults `cmd_timeout` via `app_info.get_verify_timeout(default=120.0)` and exports `{ENV_PREFIX}_VERIFY_TIMEOUT` into the subprocess environment when unset so child runners know the outer wall-clock ceiling.
  2. `pretense` (`WatchdogMonitor.resolve_suite_deadline`) derives an overall suite deadline (`suite_start + max(10.0, outer - 15.0)`) from `AUTOFAB_VERIFY_TIMEOUT` / `CLEANROOM_VERIFY_TIMEOUT` and clamps each target's effective watchdog (`min(per_target_timeout, remaining_budget)`), while also registering `SIGUSR1` with `faulthandler` when supported.
  3. Role templates with chained static preludes (e.g., `[roles.pretense.interface]` in `autofab_roles.toml`) pass an explicit fast per-target `--timeout` (e.g., `--timeout 30`) so single-target infinite loops fail fast with full diagnostics well inside the outer window.
- **Per-Role Workspace Smoke Verification**: [`role_check_files_smoke_test.py`](file:///Users/seanmcdirmid/projects/cleanroom/autofab/support/tests/role_check_files_smoke_test.py) dynamically discovers every non-fused role in `autofab_py/autofab_roles.toml`, provisions a fresh workspace via `WorkspaceProvisioner.commission(...)` against a valid `combined`-pipeline fixture project, and verifies `bin/get_work` and `bin/check_files` exit cleanly (`0`) without invoking any LLM.

---

### Option 3: Subagentless Interactive Workspaces

Designed for human-directed or single-agent interactive development:
- **Workspace Directory Structure**:
  ```
  projects/
  ├── autofab/                              # Main workspace (Supervisor context)
  └── autofab_autofab_role_workspaces/                        # Sibling workspaces directory
      └── session_12345/
          ├── parts_storage_high/             # High role workspace
          ├── parts_storage_planning/         # Planning role workspace
          ├── parts_storage_low/              # Low role workspace
          ├── parts_storage_lib/              # Lib role workspace (tests/ hidden)
          └── parts_storage_test/             # Test role workspace (lib/ hidden)
  ```
- **The 4-Tier Sandboxing Model**:
  1. **Tier 1 (Directory Isolation)**: Sibling directories outside main workspace prevent accidental file modification.
  2. **Tier 2 (Upstream Read-Only Masking)**: Upstream specifications are mounted with POSIX `chmod 444` write protection.
  3. **Tier 3 (Double-Blind Role Masking)**: Opposing roles are omitted completely. For example, `parts_storage_lib` contains no test files; `parts_storage_test` contains interface stubs raising `NotImplementedError`.
  4. **Tier 4 (Zero-Execution Supervisor)**: Interactive chat inspects queues and triggers CLI mutations without executing implementation logic directly.

---

### Option 1: Custom In-Process Headless Loop

An autonomous in-process agent loop designed for unattended CI/CD environments (`uv run autofab clean --harness loop`):
- **`loop_cleaner.py`**: Traverses the DAG in topological order, identifying the next dirty node.
- **`loop_driver.py`**: Runs a closed ReAct cycle:
  $$\text{Prompt(Guide, Target, Header)} \longrightarrow \text{LLM Call} \longrightarrow \text{Tool Execution} \longrightarrow \text{Observation} \longrightarrow \text{Verification}$$
- **`loop_guard.py`**: Enforces strict safety fences:
  - Repetition guard: Detects identical sequential tool invocations and breaks execution loops.
  - Step limit: Enforces maximum steps per node (default: 15) to prevent run-away token drain.
  - Test gate: Invokes `tool_runner.py` after each step; breaks out immediately upon passing all tests.

---

## 3. Historical Post-Mortems & Decommissioned Systems

### Option 2 Post-Mortem: Why In-Tree FastMCP Subagents Failed

In Option 2, Autofab attempted to enforce role isolation in a single shared directory using an external FastMCP server daemon and Antigravity `PreToolUse` hooks (`autofab_sandbox_hook.py`).

**Root Causes of Failure**:
1. **Context Window Token Explosion**: The coordinator and all subagents shared a monolithic context. Tool definitions, JSON schemas, stdout/stderr streams, and diffs accumulated rapidly. A single 4-node cleaning pass consumed 1,500,000+ tokens in 40 minutes, burning through 5-hour Google One Ultra burst quotas ($30–$50 per run).
2. **Tool-Call Indirection Overhead**: Workers did not access the filesystem directly; they invoked Python CLI wrappers that called a local HTTP daemon. Serialization latency and JSON truncation caused frequent network timeouts.
3. **Daemon Process Brittleness**: The FastMCP server process frequently orphaned locks (`.mcp.active`), failed to shut down on IDE restarts, and deadlocked on concurrent IPC sockets.
4. **Failure of Software-Only Sandboxing**: LLMs repeatedly hallucinated shell commands or bypassed software hooks using alternative shell utilities.

*Verdict*: Option 2 was completely decommissioned. Physical filesystem isolation (Option 3 and Option 4) solved all four issues permanently.

---

### Goose Harness Post-Mortem: Why Goose Was Decommissioned

An experimental harness adapter for Block's Goose CLI agent (`--harness goose`) was developed and tested.

**Root Causes of Decommissioning**:
1. **Lack of Structured IPC**: Goose operated via an interactive TTY shell without a stable JSON RPC interface, causing frequent terminal parsing deadlocks during long test executions.
2. **Incompatible Working Directory Model**: Goose did not support dynamic workspace context switching per round, requiring fragile symlink-swapping hacks at the shell root.
3. **Platform Redundancy**: DeepSeek Harness (`dsh`) provided identical local CLI capabilities with superior structured telemetry, native socket event streaming, and rock-solid process stability.

*Verdict*: Goose was turndowned, and all related code was deleted.

---

## 4. Logless State & In-Band Source Metadata Specification

### The Logless State Invariant

Autofab maintains **zero external state registries** (no `.autofab.textproto`, no SQLite databases, and no out-of-band audit logs). The repository file system and Git object tree are the sole sources of truth. All lifecycle state is embedded directly inside managed source files.

---

### Header Syntax & Field Schema

#### Markdown Artifacts (`high/*.md`, `planning/*.md`, `scenarios/*.md`)
```markdown
<!-- AUTOFAB METADATA
LAST_CLEANED: 047a949f2b8e3a1d9c7e5f4a8b2c1d0e9f8a7b6c
LAST_CHANGED: 047a949f2b8e3a1d9c7e5f4a8b2c1d0e9f8a7b6c
CODE_HASH: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
FEEDBACK: [from qa at 2026-10-16T12:00:00Z]
Verification failed: PathNormalizer rejects valid Windows UNC paths.
-->
```

#### Python / Python Interface Artifacts (`low/*.pyi`, `lib/*.py`, `tests/*_test.py`)
```python
# AUTOFAB METADATA
# LAST_CLEANED: 047a949f2b8e3a1d9c7e5f4a8b2c1d0e9f8a7b6c
# LAST_CHANGED: 047a949f2b8e3a1d9c7e5f4a8b2c1d0e9f8a7b6c
# CODE_HASH: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
# SPEC_QA_AUDIT: 2026-10-16T12:00:00Z PASSED git:047a949f
# QA_AUDIT: 2026-10-16T12:05:00Z PASSED git:047a949f
```

- **`LAST_CLEANED`**: The UTC timestamp recording when the cleaning round *started* (captured as `assigned_at` when `bin/get_work` pulled upstream inputs and assigned pending work, falling back to submit time when invoked directly outside a round). Using the round-start timestamp prevents a TOCTOU race where an upstream dependency `A` is modified and re-cleaned while downstream `B` is already mid-round: `A.LAST_CHANGED > B.LAST_CLEANED` remains true, ensuring `B` is re-cleaned against the newer `A`.
- **`LAST_CHANGED`**: The UTC timestamp (or Git commit hash) of the latest substantive edit to this file or any of its upstream dependency contracts.
- **`CODE_HASH`**: SHA-256 hex digest of the sanitized file body. In the main workspace, code hashes are omitted or stripped; in role workspaces, ephemeral code hashes are computed dynamically on writable files during synchronization to detect agent modifications.
- **`DIRTY:`**: Explicit in-band dirty tag (`# DIRTY: <reason>`) recording why a target requires cleaning. Marking a node dirty sets this tag without deleting `LAST_CLEANED`, preserving clean provenance while unambiguously signaling dirtiness. Marking clean clears the `DIRTY:` tag.
- **`FEEDBACK:`**: Ephemeral diagnosis block injected upon failure or blame.
- **`<ROLE>_AUDIT:`**: In-band attestation stamps applied by auditor roles, stamped with the round-start timestamp (`assigned_at` when available) so mid-round upstream changes invalidate the audit.

#### Role Workspace Metadata Projection
To protect model context budgets and prevent subagents from misinterpreting internal lifecycle state, role workspaces receive filtered metadata headers:
- Only `CHANGE`, `FEEDBACK`, and ephemeral `CODE_HASH` are projected into role workspaces.
- Canonical lifecycle stamps (`LAST_CLEANED`, `LAST_CHANGED`, audit stamps) remain exclusively in the main workspace.
- The in-process loop harness (`--harness loop`) operates directly against main workspace metadata.

---

### Sanitization & Hashing Algorithm

To ensure hashing is deterministic and immune to metadata changes:
1. Parse the file lines sequentially.
2. Strip out all lines belonging to the metadata block (`<!-- AUTOFAB METADATA ... -->` or `# AUTOFAB METADATA ...`).
3. Strip trailing whitespace from remaining lines and normalize line endings to `\n`.
4. Compute `sha256(sanitized_utf8_bytes).hexdigest()`.

When a file is submitted, Autofab checks if `current_code_hash == recorded_code_hash`. If equal, no substantive content changed, preventing redundant cascading invalidations.

---

### Star-Dependency Cascades & Forward Dirtiness Evaluation

Autofab models dependencies as a directed acyclic graph (DAG). Dirtiness is evaluated dynamically:

$$\text{is\_dirty}(N) \iff \begin{cases}
\text{True} & \text{if } N.\text{LAST\_CLEANED is missing} \\
\text{True} & \text{if } \text{sha256}(N.\text{body}) \neq N.\text{CODE\_HASH} \\
\text{True} & \text{if } \exists U \in \text{Upstream}(N) : U.\text{LAST\_CHANGED} \neq N.\text{LAST\_CLEANED} \\
\text{False} & \text{otherwise}
\end{cases}$$

When an upstream specification ($U$) changes, `autofab submit` sets $U.\text{LAST\_CHANGED} = \text{HEAD}$.
Every downstream dependent $N$ immediately evaluates to dirty because $U.\text{LAST\_CHANGED} \neq N.\text{LAST\_CLEANED}$, triggering an automatic downstream cleaning cascade.

---

## 5. Auditor Roles, Attestation & Feedback Architecture

### Auditor Roles as First-Class Certifiers

Auditors are read-only certifiers that verify consistency between artifacts:
- **`spec_qa`**: Verifies that `low/*.pyi` and `scenarios/*.md` completely ground all contracts in `planning/*.md`.
- **`test_spec_qa`**: Semantic auditor (Stage 2, standard pipeline) verifying that `tests/*_test.py` covers all contracted requirements in `low/*.pyi` with broad inputs and strict assertions before `qa` runs (`TEST_REQ_AUDIT`); skippable via the `skip_spec_qa` experiment.
- **`pretense_spec_qa`**: Semantic auditor (Stage 2, pretense pipeline) verifying that `pretense/*_pretense.py` enforces all `[slug:...]` contracts in `low/*.pyi` with broad preconditions and strong postconditions before `pretense_qa` runs (`PRE_REQ_AUDIT`); skippable via the `skip_spec_qa` experiment.
- **`qa`**: Verifies that `tests/*_test.py` strictly adheres to `low/*.pyi` and exercises 100% of contracts against `lib/*.py`.
- **`coverage`**: Verifies 100% statement and semantic branch coverage.

---

### Resolving the "0-Byte Paradox" via In-Band Attestation

In traditional build systems, tools require output files. Since an auditor does not author new code, running an audit produced 0 bytes of output, making it impossible to record that the audit passed without an external database.

Autofab resolves the **0-byte paradox** by stamping verification attestations directly into the target file's in-band header:
```python
# SPEC_QA_AUDIT: 2026-10-16T12:00:00Z PASSED git:047a949f2b8e
```
The audit stamp embeds the ISO timestamp, the verdict (`PASSED`), and the Git tree hash at the time of verification.

---

### Auditor Dirtiness Evaluation

An auditor role on unit $N$ is evaluated as dirty if:
1. Any non-star feedback target file of $N$ lacks the auditor's `<ROLE>_AUDIT:` stamp.
2. Any feedback target file of $N$ has `LAST_CHANGED > audit_ts` (where `audit_ts` is its `<ROLE>_AUDIT:` timestamp).
3. Any intra-unit contract dependency of $N$ has `LAST_CHANGED > audit_ts`.
4. **Imported-Unit Star-Dependency Edge Case (`star_role_deps` and `star_feedback_role_deps`)**:
   - Only $N$'s own non-star `feedback_role_deps` (and same-unit `star_feedback_role_deps`) targets receive $N$'s `<ROLE>_AUDIT:` stamp on `bin/submit`. Upstream imported units referenced via `star_role_deps` (e.g., `low/<iface>.pyi`) or `star_feedback_role_deps` (e.g., `pretense/<iface>_pretense.py`) are **not** stamped by $N$'s audit (any `<ROLE>_AUDIT:` stamp on an imported file belongs to its own audit).
   - Therefore, $N$'s auditor compares each upstream imported unit's `star_role_deps` and `star_feedback_role_deps` file's `LAST_CHANGED` against `audit_ts` on $N$'s own feedback target(s). If `dep.LAST_CHANGED > audit_ts`, $N$'s auditor is dirty—even if $N$'s intermediate producer submitted unchanged (`LAST_CLEANED` bumped without bumping `LAST_CHANGED`).

---

### Feedback Injection & Context Budget Protection

When an audit fails or a worker blames an upstream artifact, feedback is injected directly into the upstream file's `FEEDBACK:` header:
```markdown
<!-- AUTOFAB METADATA
FEEDBACK: [from spec_qa at 2026-10-16T12:00:00Z]
Low stub `PathNormalizer.normalize()` missing precondition checking for null bytes.
Amend planning/core.md [contract:path_sanitization] before re-stamping.
LAST_CLEANED: ...
-->
```

**Context Budget Protection Rules**:
- **Bounded Size**: The `FEEDBACK:` block is clamped to `max_feedback_chars` (default: 1,000 characters).
- **FIFO Eviction**: New feedback replaces older entries to avoid context window explosion.
- **Automatic Clearance**: When the upstream node successfully passes cleaning and is stamped clean, the `FEEDBACK:` block is automatically purged.

---

## 6. Specification Grounding & Physical Workspace Assembly

### The Formal Grounding Invariant

Every class, method, helper function, and external import in `lib/*.py` must be explicitly grounded in an upstream specification. Uncontracted "speculative" code is strictly prohibited.

In `low/*.pyi`, every non-public member and internal collaborator must declare a `GROUNDING:` section:
```python
class ManifestHasher:
    """Computes deterministic tree hashes for workspace manifests.
    
    GROUNDING:
    Implements manifest integrity contracts from planning/manifest_impl.md Section 4.
    Used by WorkspaceAssembler to certify sandbox immutability.
    """
    def compute_tree_hash(self, root: str) -> str: ...
```

---

### Physical Workspace Provisioning & Permission Masking

The `parts/workspace` module provisions isolated sibling sandboxes:
```
../autofab_autofab_role_workspaces/<session_id>/<scope>_<role>/
├── autofab/                     # Symlinked package root
│   └── parts/
│       └── storage/
│           ├── high/                   # Upstream: chmod 444 (Read-Only)
│           ├── planning/               # Upstream: chmod 444 (Read-Only)
│           ├── scenarios/              # Upstream: chmod 444 (Read-Only)
│           ├── low/                    # Target: chmod 644 (Writable)
│           └── lib/                    # HIDDEN (Double-blind isolation)
```

1. **Target File**: Staged as a writable file (`chmod 644`).
2. **Upstream Specifications**: Mounted as read-only copies or symlinks with `chmod 444`. Any attempt by the worker to edit an upstream file results in an OS permission denied error.
3. **Hidden Roles**: Sibling and downstream roles are omitted entirely. A `lib/` worker cannot see `tests/`; a `tests/` worker cannot see `lib/`.
4. **Package Projections**: Top-level packages are symlinked so native imports (`import autofab...`) work seamlessly without PYTHONPATH hacks.

---

### Minimal Hermetic Role Workspace Provisioning & Clutter Eradication

To prevent context pollution, token waste, and agent distraction during autonomous multi-agent execution, Autofab enforces strict hermetic minimalism when provisioning role workspaces (`parts/workspace/` via `provision_impl.py`, `sync_impl.py`, `scaffold_impl.py`, and `roles_impl.py`).

#### 1. Problem: Monolithic Workspace Clutter
In earlier designs, workspace provisioners naively copied entire methodology directories (`autofab_py/`) into the sibling sandbox:
- Dumping full configuration manifests (`autofab_roles.toml`, `pyright_spec.json`) into the sandbox root.
- Dumping all 8 methodology guides into `guides/` and all starter templates into `templates/`.
- Creating redundant methodology subdirectories in the workspace root.
- Searching for non-existent legacy ghost files (such as `autofab_py_roles.toml`).

When LLM agents inspected their directory via tools (`ls`, file readers), these irrelevant files distracted the model, induced repetitive inspection loops, bloated input contexts, and consumed tokens unnecessarily.

#### 2. Architecture: Zero-Clutter Hermetic Sandboxing
Autofab eliminates workspace clutter through five architectural controls:

1. **Purging Ghost Manifest References**:
   - `autofab_roles.toml` is the sole canonical manifest. All fallback loops to `autofab_py_roles.toml` were completely purged across `roles_impl.py`, `provision_impl.py`, `role_registry_impl.py`, `manifest_loader_impl.py`, and `benchmark_impl.py`.

2. **Zipapp Bundling of Role Configurations**:
   - `scaffold_impl.py` packages `autofab_roles.toml` directly inside the standalone runner zipapps (`bin/*`).
   - `roles_impl.py` dynamically loads role definitions directly from the internal zipapp bundle or in-memory caches, removing any requirement for role manifests to exist in the workspace filesystem.

3. **Workspace Root Stripping**:
   - `provision_impl.py` and `sync_impl.py` strictly prohibit copying `autofab_roles.toml`, `pyright_spec.json`, or starter templates into the workspace root.
   - Redundant methodology directories (`autofab_py/`) are never created in the sandbox root.

4. **Selective Single-Guide Provisioning**:
   - The provisioned `guides/` directory contains **strictly the single companion guide designated for the assigned role** (e.g., `guides/low_to_test.md` for `test`, `guides/low_to_lib.md` for `lib`, `guides/spec_qa.md` for `spec_qa`).
   - Irrelevant companion guides are excluded, guaranteeing that worker subagents read only the contract instructions pertinent to their active role.

5. **Minimal Runtime Support for Hermetic Execution**:
   - The workspace maintains strictly `support/lib/` containing only the user-facing runtime primitives (`framework.py`, `framework.pyi`, `lifecycle.py`, `lifecycle.pyi`) so that `pyright` and `pytest` cleanly resolve runtime dependencies of code under test without import errors.
   - Minimal project scaffolding is preserved: `pyproject.toml`, `uv.lock`, `.python-version`, `.autofab_role.json`, `AGENTS.md`, and `bin/` tools.

---

### Workspace Undo, Snapshotting & Pre-Tool Checkpoint Architecture

To protect role workspaces from unrecoverable edit errors, tool envelope truncations, or accidental code wipes without interfering with fine-tuned harness editing tools, Autofab implements a non-invasive, Git-backed workspace snapshot and revert architecture:

1. **Local Git Tracking Initialization**:
   - During `provision_impl.commission`, an isolated local git repository (`git init`) is initialized inside the newly provisioned role workspace.
   - Configures a local committer identity (`Autofab Worker <worker@cleanroom.local>`) and writes `.gitignore` excluding caches, logs, and dirty state buffers (`.pending_work.json`, `.blame_buffer.json`).
   - Commits all scaffolded files as the `Initial workspace snapshot`.

2. **Pre-Tool Lifecycle Checkpoints**:
   - Before executing file mutation tools (`edit_file` / `write_file` in Antigravity; `edit` / `write` in DeepSeek Harness), agent harness lifecycle hooks (`PreToolUse` in `.agents/hooks.json`; `hooks.pre_tool` in `.cleanroom/dsh_patch.yml`) automatically invoke `./bin/checkpoint pre-edit`.
   - If working directory changes exist, a git commit snapshot is recorded immediately before the destructive tool runs.
   - For Antigravity hooks, `bin/checkpoint` outputs `{"decision": "allow"}` on stdout, allowing the tool execution to proceed without user intervention.

3. **Milestone Verification Checkpoints**:
   - In `check_impl.run_check_files`, whenever all static checks, linters, and test rules pass with zero errors, an automatic milestone git commit snapshot is recorded (`Checkpoint: verified <target>`).
   - This ensures verified, passing code states are permanently preserved in git history.

4. **Instant In-Workspace Rollback & Diff Utilities**:
   - `bin/revert` and `bin/checkpoint` are packaged as standalone executable zipapps into `bin/`.
   - `bin/revert [target]` restores a specific file or the entire workspace back to `HEAD` (reverting unviable edits or file truncations without resorting to `bin/fail`).
   - `git restore <target>` and `git diff <target>` are explicitly permitted and instructed in `AGENTS.md` instructions, while external git operations (pushes/fetches) remain strictly prohibited.

---

### Retirement of Legacy Build Artifacts

All legacy Bazel markers have been purged:
- Deleted all `MODULE.bazel`, `BUILD.bazel`, and `bazel_manifest_ext` references.
- All tools dynamically resolve package roots relative to the nearest `.git` directory, `pyproject.toml`, or `BUILD_WORKSPACE_DIRECTORY`.

---

## 7. Packaging, Distribution & CLI Execution Architecture

### Native Python Packaging (`pyproject.toml` + `uv`)

Autofab is packaged as a standard Python package managed with `hatchling` and `uv`:
```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "autofab"
version = "0.1.0"
description = "Literate, specification-driven neural compilation and double-blind agentic engineering framework"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "pydantic>=2.0",
    "pyyaml>=6.0",
    "tomli>=2.0; python_version < '3.11'",
]

[project.scripts]
autofab = "autofab.parts.control.lib.autofab_cli:main"
```

---

### Dynamic Workspace Root Derivation

Autofab tools derive the active workspace root dynamically in this precedence order:
1. Explicit `--workspace-root <path>` CLI argument.
2. `BUILD_WORKSPACE_DIRECTORY` environment variable (if invoked via build runners).
3. Ascending filesystem search for `pyproject.toml` or `.git`.
4. Current working directory (`os.getcwd()`).

Hardcoded repository paths or directory names are strictly prohibited by Autofab behavioral rules.

---

### Ephemeral Zero-Install Distribution (`uvx`)

Autofab supports zero-install execution on arbitrary repositories via `uvx`:
```bash
uvx autofab orchestrate //my_project/parts/auth#lib
```
`uvx` downloads the ephemeral Autofab wheel, executes the coordinator, builds the sibling workspaces, and cleans the target without requiring Autofab to be cloned into the target project.

---

### Unified CLI Command Architecture

All CLI commands are routed through `autofab/parts/control/lib/autofab_cli.py`:

```
autofab <subcommand> [arguments] [options]
```

- **`orchestrate <scope> [target_role]`**: Launches autonomous multi-agent wave coordinator (Option 4).
- **`clean <scope> [target_role] [--harness loop|dsh|antigravity]`**: Cleans target using chosen harness.
- **`work-queue <scope> [target_role]`**: Returns topologically sorted list of dirty nodes.
- **`commission <target>#<role>`**: Provisions isolated sibling workspace sandbox.
- **`decommission <target>#<role>`**: Destroys active sibling workspace sandbox.
- **`submit <target>#<role> --change-summary="..."`**: Verifies tests and marks target clean.
- **`fail <target>#<role> --reason="..."`**: Rejects target and records failure feedback.
- **`blame <target>#<role> --upstream=<node> --reason="..."`**: Injects feedback into upstream spec.
- **`mark-clean <target>#<role>`**: Explicitly marks target clean without code changes.
- **`dirty <scope>`**: Lists all dirty nodes and their triggering dependency causes.
- **`coverage <scope>`**: Runs statement and branch coverage analysis.
- **`check_files <scope>`**: Validates file format compliance and metadata headers.

---

## 8. Multi-Harness Telemetry & Desktop Integration

### DeepSeek Harness (`dsh`), Web Daemon, Direct JSON-RPC Integration & Cordis Shell

Autofab provides deep integration with DeepSeek Harness (`dsh`) across direct JSON-RPC client-server communication, local CLI workflows, and remote browser-accessible daemon environments (fully documented in [`design-docs/dsh.md`](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/dsh.md)):

1. **DSH Web Background Daemon & Remote Access**:
   - Managed as a macOS background daemon via `launchd` (`~/Library/LaunchAgents/com.deepseek.dsh-web.plist`) listening on web port 3080 and internal bridge port 47821.
   - Remote access authenticated via dynamic active token extracted from `~/.dsh/dsh-web.log`: `http://seans-macbook-pro-2.local:3080/?token=<active_token>`.
   - Browser-trust boundary enforced against `trustedHosts` in `~/.dsh/profiles/web/cordis.patch.yml`.
   - Enforces the Cleanroom Lean Preset (`preset-standard`), exposing strictly `bash_run` to reduce tool overhead from 5.5K to 1.7K tokens.

2. **Visual Subagent Hierarchy Plugin (`dsh-autofab-hierarchy`)**:
   - Native Cordis UI plugin deployed at `~/.dsh/profiles/web/plugins/dsh-autofab-hierarchy/`.
   - Mounts directly into the navigation sidebar above **Ungrouped**, hiding flat `[<scope>] <role>` items and presenting them as collapsible run containers.
   - Subscribes to live coordinator state via `/autofab/api/state` connected to `~/.dsh/autofab_state.json`.
   - Renders live wave status with SVG vector indicators (zero emoji rule), interactive role selection bringing worker sessions directly to the main viewport, and collapsible historical waves ("Prior waves").
   - Provides interactive run deletion via a hover trash icon calling `POST /autofab/api/delete-scope` to cleanly terminate sessions in the session manager.

3. **Workspace Retention & Selective Recycling (`benchmarks/runs/`)**:
   - Retains complete execution trees under `benchmarks/runs/<suite>_<model_slug>_<index>/` with `flight_status.json`.
   - Preserves failed runs strictly in-place (no `.failed` renaming) for direct inspection and debugging, automatically advancing run index ($N \to N+1$).
   - Automatically recycles finished run slots upon re-execution.

4. **Direct JSON-RPC Remote Orchestration**:
   - Autofab connects directly to the running DeepSeek Harness server over JSON-RPC via HTTP.
   - Discovers active desktop endpoints and authentication credentials dynamically from the Cordis desktop SQLite cookie store (`cookies.sqlite`).
   - Invokes structured RPC methods (`workspace/create`, `session/create`, `session/prompt`) to drive subagent rounds directly against the running server.
   - Completely eliminates kernel write-lease contention (`flock` on `session.lock`) when running alongside an active Cordis desktop UI session, preventing UI session forking and deadlocks.
   - Retains automatic fallback to headless CLI invocation (`dsh exec`) when no desktop server instance is discovered.

5. **`dsh_telemetry` Background Daemon**:
   - Runs a non-blocking UNIX domain socket server listening for subagent lifecycle events.
   - Emits structured JSON events: `{"event": "subagent_start", "scope": "...", "role": "...", "workspace": "..."}`.
   - Tracks per-round token usage, execution time, and tool call frequency.

6. **Cordis Desktop Shell Overlay**:
   - Injects real-time status badges into the Cordis desktop shell.
   - Displays active cleaning waves, dirty dependency DAGs, and subagent process health.

---

### Google Antigravity Integration, Native Desktop IPC (`agentapi`) & Rate Economics

In Google Antigravity environments, Autofab operates seamlessly across interactive pair programming, autonomous multi-agent coordination, and automated benchmarking flights:

1. **Zero-Execution Coordinator Registration**:
   - Registers the `autofab_coordinator` agent definition equipped strictly with DAG scheduling tools (`work-queue`, `invoke_subagent`, `manage_subagents`, `send_message`).
   - Emits the `AUTONOMOUS ANTIGRAVITY COORDINATION DIRECTIVE` for zero-friction handoff when invoked via `autofab orchestrate` or `autofab clean --harness antigravity`.

2. **Elimination of Background Prompt Starvation via Native Desktop IPC (`agentapi`)**:
   - In the Antigravity desktop IDE, CLI processes that run longer than 10 seconds (such as batch cleaning or cross-model benchmark evaluations) are automatically converted into background support tasks.
   - Standard stdout is directed to task logs (`.system_generated/tasks/task-X.log`), suppressing the flight target scope from the chat model's step context and risking process stall.
   - Autofab detects the desktop app environment dynamically (`ANTIGRAVITY_AGENT == "1"`) and locates the bundled `agentapi` executable via `$ANTIGRAVITY_AGENTAPI_EXE`, `PATH`, or `~/.gemini/antigravity/bin/agentapi`.

3. **Reactive Wakeup Protocol (`agentapi send-message`)**:
   - Autofab extracts `ANTIGRAVITY_CONVERSATION_ID` from the environment and executes:
     ```bash
     agentapi send-message --title "Autofab Coordinator Directive" \
       "$ANTIGRAVITY_CONVERSATION_ID" \
       "Clean all dirty nodes in <scope> using autofab_coordinator"
     ```
   - This delivers a high-priority reactive wakeup event directly into the active chat session, resuming the supervisor model immediately with the explicit flight scope without waiting for background stdout polling.

4. **Headless Tab Dispatch (`agentapi new-conversation`)**:
   - For empirical benchmarking and unattended flight execution, Autofab supports `--antigravity-dispatch=new-conversation`:
     ```bash
     agentapi new-conversation --title="Autofab Coordinator: <scope>" -- \
       "Clean all dirty nodes in <scope> using autofab_coordinator"
     ```
   - This provisions a dedicated coordinator conversation tab in the desktop sidebar, isolating benchmark supervisor activity from the user's main chat canvas.

5. **Flight State Persistence & Resilient Fallback**:
   - Active flight metadata is written atomically to `.autofab/active_flight.json` upon launch and deleted upon DAG convergence.
   - If `agentapi` or conversation IDs are unavailable (e.g. headless CI environments or standard bash terminals), Autofab falls back gracefully to standard synchronous stdout directives.

6. **Rate Economics & Model Tier Allocation**:
   Autofab employs token-conscious prompting adhering to production rate limits:

| Model Tier | Cost per 1M Input Tokens | Cost per 1M Output Tokens | Role Suitability |
| :--- | :--- | :--- | :--- |
| **Gemini 2.5 Flash** | \$0.075 | \$0.30 | High-speed linting, scenario formatting, syntax validation |
| **Gemini 2.5 Pro** | \$1.25 | \$5.00 | Planning, low-level spec generation, complex test authoring |
| **Gemini 3.0 Pro** | \$2.50 | \$10.00 | Architectural HLS authoring, cross-package arbitration |

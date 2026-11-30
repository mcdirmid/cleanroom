# benchmark_impl implementation component

## Intent

Executing empirical benchmark flights across divergent language model providers and local runtime engines requires an automated orchestration pipeline that abstracts subagent harnesses, extracts granular telemetry from execution logs, applies rigorous static and runtime verification gates, and formats comparative evaluation reports. The benchmark_impl implementation component coordinates these operations as a unified system service.

By standardizing on a model catalog loaded dynamically from declarative configuration files with published rate cards, a suite catalog spanning standard library and heavyweight systems archetypes, an automated log harvester, and two-pass verification gates, the component provides robust infrastructure for empirical research and continuous efficiency tracking.

## Factored Contracts

### Typing

- A system's benchmark evaluator coordinates benchmark flight execution, log harvesting, verification evaluation, and reporting.
- A model catalog maps model identifiers to model specifications.
- A suite catalog maps suite names to benchmark units.

### Contracts

- The benchmark evaluator maintains a model catalog mapping model keys to model specifications loaded dynamically from declarative configuration files across capability tiers. [maintain_model_catalog]
- The benchmark evaluator provides access to the active model catalog. [provide_model_catalog]
- The benchmark evaluator maintains a suite catalog discovered dynamically from benchmark parts directory names organizing benchmark units across target suites. [maintain_suite_catalog]
- The benchmark evaluator provisions a concise sequential ephemeral flight scope directory under the benchmark runs container (e.g. `benchmarks/runs/<suite>_<model_slug>_<index>`) preserving the package structure of the benchmark unit's enclosing scope, copying scope configuration and the target unit into the flight scope, configuring the methodology pipeline explicitly as pretense, combined, or standard, rewriting benchmark imports across copied sources to reference the flight scope package while disallowing bare parts imports, and purging orphaned role workspaces when the flight scope slot is recycled, to isolate role workspaces and prevent concurrent flight collisions. [provision_flight_scope]
- The benchmark evaluator executes a benchmark flight for a designated model specification and benchmark unit under a research question tag and harness mode, deleting all existing conversations matching `[<flight_scope>]` from DeepSeek Harness when starting a new benchmark run or recycling a flight scope slot, supporting platform IPC dispatch via agentapi and active flight state persistence while monitoring clean convergence for asynchronous subagent harness flights, deriving default timeout ceilings dynamically from model configuration parameters (`run_timeout_seconds` in `model_configs.toml`) when unspecified, failing fast when the Antigravity harness is selected outside of an active Antigravity environment, announcing headless coordination initiation and streaming real-time execution progress to standard output without in-memory blocking for headless harnesses, routing baseline flights through the unified Autofab clean orchestrator targeting the designated fused role (`combined_baseline`, `pretense_baseline`, or `baseline`) with relaxed intra-fuse prerequisites, verifying and harvesting all constituent units across the fused role without custom non-fused developer code paths, and recording the methodology as `combined_baseline` (or `pretense_baseline`, or `baseline`). [execute_benchmark_flight]
- The benchmark evaluator captures wall clock elapsed time and generates a unique flight identifier and ISO timestamp for each flight. [capture_flight_timing_and_identifier]
- The benchmark evaluator harvests flight telemetry by parsing round and step log files modified after flight commencement or subagent session transcripts from an active subagent harness environment, distinguishing coordinator and baseline developer subagent transcripts from individual role worker transcripts and parent caller sessions. [harvest_flight_telemetry]
- The benchmark evaluator extracts non-cached inbound tokens, cached inbound tokens (including `cache_read_tokens` and `cached_tokens` fields), outbound tokens, and step duration latencies from participant conversations, and tallies role execution rounds across target role worker dispatch waves while excluding coordinator sessions from role rounds, recording exactly one execution round under the baseline role for baseline flights. [extract_token_and_latency_metrics]
- The benchmark evaluator computes total tokens and financial cost using the model specification's rate card. [compute_flight_totals_and_cost]
- The benchmark evaluator evaluates verification outcomes through two-pass verification gates against the target benchmark unit directory within the active flight scope, assessing Pretense test verification (`uv run pretense`) when pretense is requested, composite unit test and pretense gates when combined methodology is requested, or pytest otherwise, dynamically assembling constituent package and runtime support paths (including enclosing runs containers for ephemeral flight scopes) into the execution environment, test runner search path, and type-checking project configurations. [evaluate_verification_outcomes]
- When simulated execution is requested, the benchmark evaluator produces synthetic telemetry scaled to the benchmark unit archetype size and marks verification gates as passing. [simulate_benchmark_flight]
- The benchmark evaluator serializes each flight trace to a structured JSON file matching the canonical schema under a benchmark logs directory. [serialize_flight_trace_json]
- The benchmark evaluator formats flight traces into a markdown summary report presenting model tiers, status indicators (marking PASS or FAILED with defect diagnostics), token metrics, financial costs, wall clock durations, and verification outcomes. [format_markdown_summary_report]
- The benchmark evaluator archives synthesized library, test, and Autofab event log files into sequential run files under the benchmark results directory exclusively for successful flights that pass verification gates (zero unit test failures, at least one passing test, zero type errors, passing specification linters, and clean DAG convergence with exit code zero), embedding flight telemetry comments in the library file, appending -baseline to the results directory for baseline flights, appending -pretense when pretense is requested, appending -combined when combined methodology is requested, appending -dual_baseline when dual-baseline methodology is requested, appending -combined-baseline or -pretense-baseline when combined with baseline, appending the active experiment identifier suffix (e.g. -[experiment]) when an experiment is configured, discovering active slot source directories dynamically from the role registry, preserving multi-file implementations in lib\_<N>.py, archiving edge-case documentation files from doc/\*.md when present as doc\_<N>.md, archiving event log when present as autofab\_<N>.log, and skipping archival when dry-run mode is active or when a flight fails verification gates. [archive_flight_artifacts]
- The benchmark evaluator drains pre-existing library and test files from the target benchmark unit directory within the flight scope before execution (including `lib/`, `tests/`, `pretense/`), sweeps orphaned prior flight directories and role workspaces, marks specifications clean up to specification QA within the flight scope (synchronizing in-band specification metadata and running `autofab mark-clean <flight_unit> --up-to-role spec_qa`) to ensure only library implementation, unit tests, and QA verification are evaluated, and concludes the flight scope lifecycle after flight completion and archival, writing `flight_status.json` recording completion status (`finished` for passing flights, `failed` for failed flights) and verification outcome to preserve the working tree on disk for inspection without moving to a `.failed` directory, recycling only finished runs on subsequent executions while preserving failed runs for inspection. [drain_benchmark_unit_workspace]
- The benchmark evaluator processes command-line arguments to resolve a single target model per flight via `--model` (or `--models`, strictly rejecting comma-separated model lists to prohibit multi-model sequential execution), benchmark suites using discovered benchmark part names, tier filters, research question tags, unit count limits, harvest flight identifiers, baseline evaluation flags disallowing the loop harness, methodology options (`--method` accepting `standard`, `pretense`, or `combined`, with `--standard`, `--pretense`, and `--combined` as non-deprecated CLI aliases), active experiment identifiers via `--experiment` (defaulting to `structured_blame` for non-baseline flights unless disabled via `--disable_experiment <name>` or `--no-experiment`), and execution modes (`--dsh-web` for DeepSeek Harness Web loopback bridge execution), executing the matrix, reporting results, and returning exit code 0 when all flights pass verification or 1 when any flight fails. [process_command_line_arguments]

### Woven Contracts

- Benchmark execution coordinates flight dispatch, flight scope provisioning, log harvesting, rate calculation, verification evaluation, artifact archival, workspace draining, JSON trace serialization, and report formatting. [maintain_model_catalog, provide_model_catalog, maintain_suite_catalog, provision_flight_scope, execute_benchmark_flight, capture_flight_timing_and_identifier, harvest_flight_telemetry, extract_token_and_latency_metrics, compute_flight_totals_and_cost, evaluate_verification_outcomes, simulate_benchmark_flight, archive_flight_artifacts, drain_benchmark_unit_workspace, serialize_flight_trace_json, format_markdown_summary_report, process_command_line_arguments]

## Grounding

### Knowledge Provisions

- Automated benchmark flight execution, dynamic model catalog loading, verification evaluation, and reporting service. [benchmark_evaluation_service]

### Inherited Deferred Requirements

- Language model execution harness and filesystem verification execution.
  - Grounded: [benchmark_evaluation_service]

### Knowledge Requirements

- Declarative model configurations and rate cards.
  - Grounded: [model_config_ext: [model_configuration_schema_extraction]]
- User configuration directory and paths.
  - Grounded: [app_info_ext: [user_configuration_paths]]
- Target model and benchmark unit parameters.
  - Grounded: [caller input, benchmark_evaluation_service]

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-19T18:45:00Z
LAST_CHANGED: 2026-11-11T23:15:00Z
CHANGE: Resolve flight scope container in verification gate pythonpath and type-checking paths
SPEC_QA_AUDIT: 2026-10-19T19:35:00Z
-->

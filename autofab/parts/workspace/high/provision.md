# provision interface component

imports: session, autofab_files_ext, role_registry

## Purpose

The provision interface component defines operational contracts for commissioning directory-scoped Autofab role workspaces with strict permission isolation and deployed runner executables.

Uncontrolled read-write access across an entire codebase leads to accidental cross-tier modifications, out-of-scope code drift, and unintended edits to upstream contracts. Autonomous agents require hermetic environments where upstream contracts are strictly immutable, target files are explicitly bounded, and interaction is mediated through dedicated helper tools. The provision interface component establishes contracts for creating isolated role workspace trees, copying target and contract files with read-only permission enforcement (`chmod 444`), and deploying self-contained runner tools into `bin/`.

**Out of scope:** The provision interface component does not harvest code changes to the main repository, calculate topological task dirty queues, or evaluate code coverage; these are handled by other components.

**Delegated:** Role metadata resolution, workspace path calculation, and registry updates are delegated to role_registry. File naming conventions for the role descriptor configuration are delegated to autofab_files_ext. Runner zipapp deployment, role metadata serialization, AGENTS.md guide synthesis, and missing target skeleton generation are delegated to scaffold.

## Types and Behavior

An agent session's *workspace provisioner* creates and configures directory-scoped role workspaces.

The workspace provisioner:

- Commissions an isolated role workspace for a specified role, directory scope, and optional component type (`"interface"` or `"implementation"`), creating the workspace directory structure, configuring role metadata, resolving the bound methodology package declared by the target scope, provisioning only the target scope directory and the promoted assets of the bound methodology package, strictly ignoring unbound repository root directories, and registering the workspace in the persistent registry. When `component_type` is `"interface"`, excludes all implementation (`*_impl*`) and external (`*_ext*`) files from both writable and read-only projections; when `component_type` is `"implementation"`, projects only implementation (`*_impl*`) files as writable while projecting interface writable-pattern files as read-only (`0o444`).

- Copies the declared writable files of the role with read-write permissions, projecting in-band metadata to expose only change, feedback, and ephemeral code hash attributes, and copies upstream contract dependencies with read-only permissions, preventing in-place clobbering of upstream specifications.

- Copies and writes files across role workspaces using buffered chunk streaming while strictly preserving POSIX mode bits (including read-only and executable flags).

- Synthesizes read-only test stubs that raise `NotImplementedError` from companion specifications into the workspace for roles declaring stub dependencies, rather than copying real implementations, preventing implementation leakage, and synchronizes or purges test stubs to keep role workspaces aligned with companion specifications.

- Deploys executable runner tools into the `bin/` directory of the workspace, packaging the work, submit, blame, fail, and coverage runners as executable scripts with execution permissions.

- Writes workspace role configuration into a hidden role descriptor file recording role identity and optional model profile settings without exposing host repository paths, configures test runner isolation to restrict test discovery to the local workspace, and synthesizes a role-tailored `AGENTS.md` guide file establishing agent constraints and tool invocation workflows.

- Locks non-writable workspace directories to read-only permissions (`0o555`) while preserving write permissions (`0o755`) on declared writable target directories and workspace roots when a role agent is active in the workspace, preventing out-of-scope mutations.

- Unlocks workspace directories with write permissions (`0o755`) upon round completion or when performing system synchronization and teardown, enabling seamless file synchronization and clean directory removal.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-22T13:50:00Z
LAST_CHANGED: 2026-11-11T14:00:00Z
CHANGE: Define dynamic workspace directory locking and unlocking across role rounds
SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
-->

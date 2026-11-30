# provision_impl implementation component

imports: session, autofab_files_ext, role_registry, scaffold, stub, src_metadata
implements: provision

## Purpose

The provision_impl implementation component realizes role workspace filesystem initialization, permission-isolated copying, executable runner script deployment, and configuration synthesis.

Provisioning isolated role workspaces requires precise file-level permission control to prevent agent hallucinations from overwriting immutable upstream contracts or deleting build rules. Incomplete workspace preparation or dangling file handles can cause agent sessions to fail on startup or corrupt subsequent runs. The provision_impl implementation component creates directory trees, selectively copies source files and build configurations, applies read-only attributes to upstream dependencies, embeds self-contained zipapp runner wrappers in `bin/`, and writes the hidden role descriptor configuration file.

**Out of scope:** The provision_impl implementation component does not parse git commits, evaluate forward dirty node propagation, or schedule multi-node builds; these are handled by other components.

**Delegated:** Role definition resolution, target directory computation, and workspace registry persistence are delegated to role_registry. File naming conventions for the role descriptor configuration are delegated to autofab_files_ext. Test stub generation and synchronization are delegated to stub. Runner zipapp deployment, role metadata serialization, AGENTS.md guide synthesis, and missing target skeleton generation are delegated to scaffold. In-band metadata extraction, projection, and ephemeral code hash generation are delegated to src_metadata.

## Types and Behavior

The workspace provisioner commissions a role workspace at the resolved workspace directory path.

The workspace provisioner:

- Validates that the target directory exists and resolves the role definition.

- Creates the role workspace working tree, copying workspace roots, project configurations (.python-version, pyproject.toml, uv.lock, model_configs.toml), and build definitions while configuring type-checking to cover the workspace without directory exclusions, configuring test runner pythonpath to include the workspace root and workspace scope parts, stripping readme declaration attributes from provisioned pyproject.toml, projecting the target scope into the workspace under the leaf directory scope name (omitting enclosing container path prefixes from the role workspace working tree), recording main_dir_scope alongside dir_scope in the role descriptor, and for authoring roles with writable targets initializing a local git tracking repository (`git init`) configured with local committer identity (`Autofab Worker <worker@autofab.local>`), writing `.gitignore` excluding internal caches, logs, and run artifacts, and recording the initial commit snapshot upon workspace commissioning, while omitting git initialization for auditor roles with zero writable targets.

- Inspects the declared role patterns to identify writable target files, upstream contract dependencies, and stub role dependencies.

- Synthesizes read-only test stubs raising `NotImplementedError` from companion specification files into the workspace for stub role dependencies, delegating stub generation and synchronization to the workspace stub synthesizer.

- Copies writable target files into the workspace with write permissions, projecting in-band metadata to expose only change, feedback, and ephemeral code hash attributes, and creating a missing target skeleton when a declared file does not yet exist on disk.

- Copies and writes files across role workspaces, applying explicit read-only, writable, or executable permissions, and evaluating conditional markdown directives against active experiments when copying markdown files.

- Synchronizes read-only test stubs for stub role dependencies across role workspaces, delegating stub updates and purging to the workspace stub synthesizer.

- Copies upstream contract dependencies and guides into the workspace with read-only permissions, evaluating conditional markdown directives against active experiments, ensuring agents cannot alter an upstream specification in place.

- Copies user-facing runtime libraries and type stubs (`lifecycle.py`, `lifecycle.pyi`, `framework.py`, `framework.pyi`, plus `pretense.pyi` strictly for Pretense roles while removing it from non-Pretense roles) into support directories with read-only permissions, projecting constituent runtime support libraries directly into `./support/lib` and all of the role's assigned companion guides (including per-component-type override guides and all companion guides across constituent roles when provisioning a fused role) into `./guides`, strictly avoiding copying templates, unneeded methodology configurations (`autofab_roles.toml`, `pyright_spec.json`), redundant package directories, or unbound repository root directories into the role workspace root, while strictly excluding internal methodology oracles, AST linters, and role runners (`build_lint_common.py`, `*_lint.py`, `autofab_role_tool.py`) from role workspace filesystems.

- Deploys self-contained executable zipapps into the `bin/` directory of the workspace, packaging compiled Python bytecode (`.pyc`) and source modules for autofab_role_tool, build_lint_common, and role verification linters inside the archive so that runners execute in-memory across Python runtime versions without exposing loose oracle files in the role workspace filesystem, deploying rollback and checkpoint runners (`bin/revert`, `bin/checkpoint`) strictly for authoring roles while omitting them for auditor roles, and deploying use-based micro-binaries (`bin/verify_lib`, `bin/verify_test`, `bin/verify_pretense`, `bin/verify_coverage`) for fused roles.

- Writes the role descriptor configuration file recording the role address, role name, and directory scope, omitting host repository paths to preserve isolation, with optional model profile attributes.

- Synthesizes an `AGENTS.md` guide containing the behavioral constraints, role instructions, and tool usage sequences tailored to the commissioned role, formatting fused authoring and arbiter self-audit directives for fused roles.

- Writes boundary rules into the guide that confine the agent to the workspace, forbid git operations while for authoring roles explicitly instructing workspace rollback commands (`bin/revert [target]`) to recover from broken edits or file truncations without calling `bin/fail`, while for auditor roles omitting git rollback guidance and explicitly instructing that auditors must never modify files or execute git rollback commands, and declare the main repository read-only, and writes a contamination tripwire that mandates an immediate abort upon reading an out-of-bounds file outside the workspace directory, while explicitly permitting and instructing file inspection of in-workspace specifications, tests, code implementations, and commit change metadata headers.

- Writes execution guidance into the guide that permits shell commands and native harness tools within the workspace directory, while mandating that Autofab target verification and round resolution proceed through prescribed `bin/` executables (`bin/get_work`, `bin/check_files`, `bin/submit`, `bin/blame`, `bin/fail`).

- Writes a fail-stop and reporting protocol into the guide that prohibits self-healing on an infrastructure traceback, error, or missing dependency, while distinguishing ordinary verification test failures and establishing an unresolvable impasse protocol where failures are recorded via `bin/fail` and escalated to the coordinator.

- Writes instructions for acting on blame and feedback into the guide, warning authoring agents that static checks do not execute tests or verify runtime logic, clarifying that passing `bin/check_files` does not mean feedback is resolved, directing authors to resolve runtime defects against contracts and tests before submitting, and mandating that auditor agents inspect target `# CHANGE:` commit headers before delivering blame to tailor feedback to what remains unaddressed without recycling identical critiques.

- Locks non-writable workspace directories to read-only permissions (`0o555`) while preserving write permissions (`0o755`) on declared writable target directories, runner `bin/`, and workspace roots when a role agent is active in the workspace.

- Unlocks workspace directories with write permissions (`0o755`) upon round completion, system file synchronization, or workspace teardown.

- Registers the new workspace descriptor in the workspace registry.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-30T05:28:00Z
LAST_CHANGED: 2026-11-11T14:00:00Z
CHANGE: Implement dynamic workspace directory locking and unlocking across role rounds
SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
-->

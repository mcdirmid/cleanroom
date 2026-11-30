# submit interface component

imports: session, dag_storage, autofab_files_ext

## Purpose

The submit interface component defines submission gating, change documentation contracts, and clean node resolution for completed targets.

Premature or undocumented task completion introduces regressions into software builds. Without strict submission gating, agents can submit targets while verification checks are failing, leave code changes undocumented, or declare modifications on audit roles that must produce zero code changes. The submit interface component verifies that target checks pass, validates in-batch dependency cleanliness, enforces change summary contracts, and marks resolved targets clean in graph storage.

**Out of scope:** The submit interface component does not edit file contents, interact with git remotes, or schedule subsequent turns; these are handled by other components.

**Delegated:** Graph storage mutations are delegated to dag_storage; workspace file conventions are delegated to autofab_files_ext; session lifecycle scoping is delegated to agent_session.

## Types and Behavior

A *submission outcome* reports the resolution of a target submission, indicating whether the submission was *accepted*, and providing an outcome *message*.

An agent session's *submission coordinator* validates and executes target submissions.

The submission coordinator:

- Verifies that verification checks for the target node are passing before allowing submission.

- Asserts that all in-batch dependencies of the target node are clean in the current turn before allowing dependent targets to submit.

- Enforces change documentation rules by requiring a change summary when workspace files were modified, forbidding a change summary when workspace files were unmodified, and forbidding change summaries when resolving auditor roles.

- Rejects submissions for targets with unresolved session feedback when no workspace files were modified, requiring file modifications to address feedback before submission can be accepted.

- Resolves accepted targets by marking the target node status as clean in graph storage with the change summary.

- Submits an auditor file target in a repository workspace by validating the target against test file submission prohibitions, discovering role context and directory scope from workspace manifest metadata when executed in an isolated workspace, updating in-band audit tags in the canonical repository with the round-start `assigned_at` timestamp (or current time outside a round) when verification checks pass, and politely accepting submission without mutating the canonical repository when verification checks fail without uncommitted staged blame.

- Submits a producer file target in a repository workspace by validating the target against read-only permissions, workspace descriptor `component_type` isolation when configured, and directory scope patterns, discovering role context and directory scope from workspace manifest metadata when executed in an isolated workspace, rejecting unmodified submissions when unacted in-band feedback metadata is present on the target file (instructing the caller to use `bin/reject` instead), requiring a non-boilerplate change delta (with optional change kind, scope, and rationale) exactly when source code was modified against `.autofab/pull_manifest.json`, rejecting slug leaks or test-file leaks in library change descriptions, updating in-band structured change metadata in the canonical repository against the prior canonical version while recording `LAST_CLEANED` as the round-start `assigned_at` timestamp, reflecting the projected workspace file, and refreshing the baseline `code_hash` in `.autofab/pull_manifest.json`.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-15T17:42:46Z
LAST_CHANGED: 2026-10-09T22:20:00Z
CHANGE: Record change summary during clean status transition without appending dirty change message
SPEC_QA_AUDIT: 2026-10-15T17:42:46Z
-->

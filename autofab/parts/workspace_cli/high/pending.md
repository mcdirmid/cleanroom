# pending interface component

imports: session, autofab_files_ext

## Purpose

The pending interface component defines operational contracts for tracking pending target files, persisting local work buffers, and evaluating pending target dirtiness within role workspaces.

Autonomous agents operating inside isolated role workspaces require persistent tracking of assigned tasks across command invocations to prevent leaving incomplete work behind when querying new batches. The pending interface component establishes contracts for inspecting pending targets, updating the pending buffer file, removing submitted or blamed targets, and verifying whether assigned targets remain dirty across local and canonical workspaces.

**Out of scope:** The pending interface component does not schedule directory-scoped dependency graphs, parse tool CLI flags, or transfer workspace files; these are handled by other components.

**Delegated:** Session lifecycle scoping is delegated to agent_session; workspace file conventions are delegated to autofab_files_ext.

## Types and Behavior

An agent session's *workspace pending manager* tracks active pending tasks within a role workspace.

The workspace pending manager:

- Inspects the local pending work buffer file, returning active pending target paths or an empty sequence when no buffer exists.

- Records assigned ready target paths and the round-start `assigned_at` timestamp into the pending work buffer file, preserving `assigned_at` across partial batch removals so downstream clean stamps reflect when inputs were pulled.

- Removes resolved targets from the pending work buffer file upon submission or blame attribution.

- Clears the pending work buffer file when all assigned tasks in the role workspace evaluate clean.

- Evaluates whether an assigned pending target remains dirty by checking in-band source metadata across the role workspace and main repository, resolving canonical lifecycle metadata from the main repository when available, treating feedback and star-role dependencies as implicit dependencies, and materializing starter templates when missing.

- Evaluates and reports dirtiness reasons and unacted feedback for pending targets across the role workspace and main repository.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-15T17:42:46Z
LAST_CHANGED: 2026-10-31T02:00:00Z
CHANGE: Add dirtiness reasons and unacted feedback evaluation for pending targets
SPEC_QA_AUDIT: 2026-10-15T17:42:46Z
-->

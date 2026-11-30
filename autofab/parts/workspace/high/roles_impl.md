# roles_impl implementation component

imports: session
implements: roles

## Purpose

The roles_impl implementation component realizes role configuration parsing, declarative constraint verification, and methodology-scoped role resolution.

Parsing role configuration declarations from diverse TOML and repository build files requires deterministic AST evaluation, schema normalization, and dependency rule enforcement. Without a unified implementation component, workspace provisioning and execution coordination risk duplicating parsing logic, bypassing auditor validation, and mishandling methodology inheritance. The roles_impl implementation component provides concrete algorithms to parse configuration documents, validate declaration constraints, normalize role patterns into glob filters, and discover package methodology bindings.

**Out of scope:** The roles_impl implementation component does not provision directory working trees, copy workspace files, or synchronize source changes; these are handled by other components.

**Delegated:** Session lifecycle scoping is delegated to agent_session.

## Types and Behavior

An agent session's *role resolver* realizes role configuration resolution and validation as a session service.

The role resolver parses role declarations from declarative configuration files (`autofab_roles.toml`), in-memory cache, bundled runner zipapp archives, or build file AST representations, normalizing source path patterns (`src_pattern` and `src_patterns`) into writable and read-only glob patterns (respecting explicit `readonly_file_patterns` overrides so downstream roles do not inherit unrelated constituent patterns from fused-role dependencies), extracting declared common specification roles and per-component-type overrides (`interface`, `implementation`, `external`, `assembly`), expanding parameterized role and fused-role `instances` by merging parameter bindings (`params`) and interpolating them into source patterns, explicit read-only patterns, verification templates, and dependencies while plumbing parameters down to constituent roles, and decoupling tool execution from workspace root configuration files. It parses fused role declarations combining multiple constituent roles, deriving unioned writable file patterns, unioned readonly file patterns, and unioned tools from the constituent roles while preserving constituent role identifiers and exposing composite fused roles marked as DAG nodes in `list_roles()`.

The role resolver validates declaration constraints across role dependencies, failing when feedback, star, or star feedback dependencies are duplicated in role dependencies, when star feedback dependencies are duplicated in feedback role dependencies or star role dependencies, when dependencies are declared as both active and silent, or when auditor roles are declared outside silent role dependencies.

The role resolver discovers methodology, pipeline, and active experiment configurations across directory scopes by inspecting package configuration files, environment overrides, and parent package hierarchies, caching parsed role definitions against configuration file modification timestamps and active experiment sets, evaluating role `enabled_if` conditions and `when` conditional dependency overrides against active experiments (omitting disabled roles and pruning them from fused roles and dependency lists), and filtering listed roles according to the scope's active pipeline (e.g. pretense or standard), defaulting to the standard pipeline when no pipeline is explicitly configured.

The role resolver resolves role definitions for unqualified role names and qualified role addresses, qualifying role definitions with their requested role addresses upon resolution.

<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-26T20:38:00Z
LAST_CHANGED: 2026-11-04T10:33:00Z
CHANGE: Default active pipeline to standard when no pipeline is explicitly configured
SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
-->

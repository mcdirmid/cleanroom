"""Low-level interface specification for roles."""

from __future__ import annotations
from autofab.parts.agent.lib.session import AgentSessionTier
from support.lib.lifecycle import Singleton

from dataclasses import dataclass, field
from typing import Mapping, Optional, Protocol, Sequence


# Contract: ComponentRoleOverrides defines per-component-type configuration overrides for a role.
@dataclass(frozen=True)
class ComponentRoleOverrides:
    """Per-component-type overrides for a role definition."""

    guide_path: str = ""
    verify_template: str = ""
    verification_success_message: str = ""
    task_prompt: Optional[str] = None
    template_command: str = ""
    silent_cross_role_deps: Sequence[str] = ()


# Contract: RoleDefinition defines the immutable configuration schema for an autonomous development role.
@dataclass(frozen=True)
class RoleDefinition:
    """Configuration definition for an autonomous development role.

    Args:
        role_name: Canonical role name.
        guide_path: Path to companion role guide.
        writable_file_patterns: Sequence of glob patterns for writable targets.
        readonly_file_patterns: Sequence of glob patterns for immutable contracts.
        feedback_role_deps: Sequence of role names receiving feedback.
        star_feedback_role_deps: Sequence of cross-unit star role names receiving feedback.
        src_pattern: Primary source file path pattern with placeholders.
        src_patterns: Sequence of source file path patterns with placeholders.
        role_deps: Sequence of intra-unit role dependencies.
        star_role_deps: Sequence of cross-unit star role dependencies.
        silent_role_deps: Sequence of intra-unit silent role dependencies.
        stub_role_deps: Sequence of intra-unit stub role dependencies.
        silent_cross_role_deps: Sequence of cross-unit silent role dependencies.
        active_component_types: Sequence of component classifications active for role.
        verify_template: Shell command template for verification.
        verification_success_message: Success message upon verification passing.
        persona: Human-readable role persona.
        workspace_files: Sequence of repository files copied into workspace.
        tools: Sequence of tool files copied into workspace.
        derive_build_template: Pre-sync command template for child build files.
        role_address: Optional full role target address.
        audit_tag: Optional metadata audit tag.
        task_prompt: Optional prompt template string.
        template: Optional path to template file.
        template_command: Optional shell command template for materializing starter templates.
    """

    role_name: str
    guide_path: str
    writable_file_patterns: Sequence[str]
    readonly_file_patterns: Sequence[str]
    feedback_role_deps: Sequence[str]
    src_pattern: str = ""
    src_patterns: Sequence[str] = ()
    role_deps: Sequence[str] = ()
    star_role_deps: Sequence[str] = ()
    silent_role_deps: Sequence[str] = ()
    stub_role_deps: Sequence[str] = ()
    silent_cross_role_deps: Sequence[str] = ()
    active_component_types: Sequence[str] = ()
    verify_template: str = ""
    verification_success_message: str = ""
    persona: str = ""
    workspace_files: Sequence[str] = ()
    tools: Sequence[str] = ()
    derive_build_template: str = ""
    role_address: Optional[str] = None
    audit_tag: Optional[str] = None
    task_prompt: Optional[str] = None
    template: str = ""
    template_command: str = ""
    pipeline: Optional[str] = None
    fused_roles: Sequence[str] = ()
    common_spec_roles: Sequence[str] = ()
    star_feedback_role_deps: Sequence[str] = ()
    component_overrides: Mapping[str, ComponentRoleOverrides] = field(
        default_factory=dict
    )
    auto_submit: bool = True
    split_component_workspaces: bool = False
    params: Mapping[str, str] = field(default_factory=dict)
    dag_node: bool = False


# Contract: RoleResolver protocol loads role configurations and validates declaration rules.
class RoleResolver(Singleton[AgentSessionTier], Protocol):
    """Resolver loading role configurations and validating declaration rules."""

    # Contract: Resolves role definition from role name or qualified address, validating dependency constraints.
    def resolve_role_definition(
        self,
        role_name_or_address: str,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> RoleDefinition:
        """Resolves a role definition from a role name or qualified role address."""
        ...

    # Contract: Loads and resolves all role definitions declared in repository or bound methodology.
    def list_roles(
        self,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> Sequence[RoleDefinition]:
        """Loads and resolves all role definitions declared in the repository or bound methodology configuration."""
        ...


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-26T20:38:00Z
# LAST_CHANGED: 2026-10-31T20:47:00Z
# CHANGE: Add src_patterns field to RoleDefinition
# --- END CLEANROOM METADATA ---

"""Low-level interface specification for scaffold."""

from __future__ import annotations
from autofab.parts.agent.lib.session import AgentSessionTier
from support.lib.lifecycle import Singleton

from typing import List, Optional, Protocol, Sequence
from . import roles


# Contract: WorkspaceScaffolder protocol scaffolds runner tools, metadata, instructions, and target skeletons.
class WorkspaceScaffolder(Singleton[AgentSessionTier], Protocol):
    """Service scaffolding runner tools, metadata, instructions, and target skeletons."""

    # Contract: Packages executable runner tools into the specified bin directory with 0o755 permissions.
    def deploy_runner_zipapps(
        self,
        bin_dir: str,
        role_def: Optional[roles.RoleDefinition] = None,
        can_blame: bool = True,
    ) -> None: ...

    # Contract: Writes role configuration metadata (autofab_files_ext.ROLE_DESCRIPTOR_FILE) in the workspace root with 0o644 permissions.
    def write_role_metadata(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        model: Optional[str] = None,
        batch_size: Optional[int] = None,
        max_feedback_chars: Optional[int] = None,
        fused_roles: Optional[Sequence[str]] = None,
        common_spec_roles: Optional[Sequence[str]] = None,
        main_dir_scope: Optional[str] = None,
        component_type: Optional[str] = None,
    ) -> None: ...

    # Contract: Synthesizes role-tailored AGENTS.md instructions in the workspace root with 0o644 permissions.
    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_def: roles.RoleDefinition,
        dir_scope: str,
    ) -> None: ...

    # Contract: Creates starter skeletons for declared writable targets absent from disk.
    def create_missing_target_skeletons(
        self,
        workspace_dir: str,
        repo_root: str,
        dir_scope: str,
        role_def: roles.RoleDefinition,
        component_type: Optional[str] = None,
    ) -> List[str]: ...

    # Contract: Writes text content to destination file and applies exact permissions.
    def write_file_with_permissions(
        self,
        dst: str,
        content: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None: ...


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-26T20:38:00Z
# LAST_CHANGED: 2026-10-29T00:40:00Z
# CHANGE: Support recording common_spec_roles in write_role_metadata
# --- END CLEANROOM METADATA ---

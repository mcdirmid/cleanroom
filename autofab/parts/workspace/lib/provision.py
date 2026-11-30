"""Low-level interface specification for provision."""

from __future__ import annotations
from autofab.parts.agent.lib.session import AgentSessionTier
from support.lib.lifecycle import Singleton

from typing import Optional, Protocol
from . import role_registry


class WorkspaceProvisioner(Singleton[AgentSessionTier], Protocol):
    """Service commissioning and decommissioning isolated role workspaces."""

    # Contract: MUST commission an isolated role workspace with permission boundaries, runner tools, and AGENTS.md.
    def commission(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        reset: bool = False,
        model: Optional[str] = None,
        component_type: Optional[str] = None,
    ) -> role_registry.WorkspaceDescriptor: ...

    # Contract: MUST copy file applying exact read-only (0o444), writable (0o644), or executable (0o755/0o555) permissions.
    def copy_file_with_permissions(
        self,
        src: str,
        dst: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None: ...

    # Contract: MUST write content with exact permissions (0o444, 0o644, 0o755, or 0o555).
    def write_file_with_permissions(
        self,
        dst: str,
        content: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None: ...

    # Contract: MUST package executable runner zipapps into bin_dir with 0o755 permissions and remove stale coverage script.
    def deploy_runner_zipapps(self, bin_dir: str) -> None: ...

    # Contract: MUST synthesize role-tailored AGENTS.md instructions in the workspace root with 0o644 permissions.
    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> None: ...

    # Contract: MUST synthesize read-only test stubs for stub role dependencies and delete orphaned stubs.
    def sync_test_stubs(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> int: ...

    # Contract: MUST restore write permissions (0o755) on all directories in a role workspace.
    def unlock_workspace_directories(self, workspace_dir: str) -> None: ...

    # Contract: MUST lock non-writable directories in a role workspace to 0o555 while preserving 0o755 on declared target directories.
    def lock_workspace_directories(
        self,
        workspace_dir: str,
        role_name: Optional[str] = None,
        dir_scope: str = "",
        repo_root: Optional[str] = None,
    ) -> None: ...


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-11-11T14:00:00Z
# CHANGE: Add unlock_workspace_directories and lock_workspace_directories contracts
# --- END CLEANROOM METADATA ---

"""Low-level interface specification for provision."""

from typing import Optional, Protocol
from support.lib.framework import operation, singleton_type
from support.lib.lifecycle import Singleton
from session import AgentSessionTier
import autofab_files_ext
import role_registry


@singleton_type("agent_session")
class WorkspaceProvisioner(Singleton[AgentSessionTier], Protocol):
    """Service creating and configuring isolated, directory-scoped role workspaces."""

    @operation
    def commission(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        reset: bool = False,
        model: Optional[str] = None,
        component_type: Optional[str] = None,
    ) -> role_registry.WorkspaceDescriptor:
        """Commissions an isolated role workspace with permission boundaries.

        POSTCONDITIONS:
        - MUST resolve the role definition for the requested role and directory scope, and resolve the bound methodology package declared by the target scope's autofab_files_ext.AUTOFAB_CONFIG_FILE.
        - MUST create the workspace directory tree including a bin directory, copying only target scope files and promoted assets belonging to the bound methodology package, while strictly ignoring unbound repository root directories.
        - WHEN reset is true, MUST clear stale pending work buffers in the workspace.
        - WHEN component_type is "interface", MUST exclude all implementation (`*_impl*`) and external (`*_ext*`) files from both writable and read-only projections, and omit them from missing skeleton generation.
        - WHEN component_type is "implementation", MUST restrict writable targets to implementation (`*_impl*`) files and project non-implementation writable-pattern files as read-only (`0o444`).
        - MUST copy writable target files with 0o644 permissions, projecting metadata headers to only retain CHANGE and FEEDBACK fields while omitting LAST_CLEANED, LAST_CHANGED, and audit tags, and recording baseline code hashes in `.autofab/pull_manifest.json`.
        - MUST copy upstream contract dependencies with 0o444 permissions, projecting metadata headers to only retain CHANGE and FEEDBACK fields while omitting LAST_CLEANED, LAST_CHANGED, and audit tags.
        - WHEN the role definition declares stub role dependencies, MUST synthesize read-only test stubs raising NotImplementedError from companion specifications without copying real implementation files.
        - MUST package executable runner tools into the bin directory with 0o755 permissions.
        - MUST write autofab_files_ext.ROLE_DESCRIPTOR_FILE role configuration in the workspace root without exposing host repository paths.
        - WHEN model is specified, MUST record model execution parameters in autofab_files_ext.ROLE_DESCRIPTOR_FILE.
        - MUST synthesize role-tailored AGENTS.md instructions in the workspace root.
        - MUST configure test runner isolation in workspace configuration files restricting test discovery exclusively to the local workspace.
        - MUST record the created workspace descriptor in the persistent registry.
        - MUST return a workspace descriptor for the newly created workspace directory.
        """
        ...

    @operation
    def copy_file_with_permissions(
        self,
        src: str,
        dst: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        """Copies a file and applies exact read-only, writable, or executable permissions.

        POSTCONDITIONS:
        - MUST copy content from src to dst using buffered chunk streaming.
        - WHEN readonly is true, MUST set permissions to 0o444.
        - WHEN executable is true and readonly is true, MUST set permissions to 0o555.
        - WHEN executable is true and readonly is false, MUST set permissions to 0o755.
        - WHEN neither is true, MUST set permissions to 0o644.
        """
        ...

    @operation
    def write_file_with_permissions(
        self,
        dst: str,
        content: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        """Writes text content to a destination file and applies exact permissions.

        POSTCONDITIONS:
        - MUST write content to dst with UTF-8 encoding.
        - WHEN readonly is true, MUST set permissions to 0o444.
        - WHEN executable is true and readonly is true, MUST set permissions to 0o555.
        - WHEN executable is true and readonly is false, MUST set permissions to 0o755.
        - WHEN neither is true, MUST set permissions to 0o644.
        """
        ...

    @operation
    def deploy_runner_zipapps(self, bin_dir: str) -> None:
        """Packages executable runner tools into the specified bin directory.

        POSTCONDITIONS:
        - MUST create bin_dir if absent.
        - MUST package runner zipapps for get_work, check_files, submit, blame, feedback, and fail tools with executable permissions (0o755).
        - MUST remove stale coverage script if present in bin_dir.
        """
        ...

    @operation
    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> None:
        """Synthesizes role-tailored AGENTS.md instructions in the workspace root.

        POSTCONDITIONS:
        - MUST resolve the role definition for role_name.
        - MUST write AGENTS.md in workspace_dir with 0o644 permissions.
        - MUST include boundary rules, contamination tripwires, permitted in-workspace shell commands and native harness tools while mandating round resolution through prescribed bin/ tools, fail-stop protocols, and role-tailored workflow instructions.
        """
        ...

    @operation
    def sync_test_stubs(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> int:
        """Synchronizes read-only test stubs for stub role dependencies.

        POSTCONDITIONS:
        - MUST resolve the role definition for role_name.
        - WHEN role declares stub role dependencies, MUST synthesize read-only test stubs raising NotImplementedError from companion specifications without copying real implementation files.
        - MUST delete orphaned stubs whose companion specifications no longer exist.
        - MUST return the count of synchronized or updated stub files.
        """
        ...

    @operation
    def unlock_workspace_directories(self, workspace_dir: str) -> None:
        """Restores write permissions (0o755) on all directories within a workspace.

        POSTCONDITIONS:
        - WHEN workspace_dir is a valid directory, MUST traverse all directory entries and set directory permissions to 0o755.
        """
        ...

    @operation
    def lock_workspace_directories(
        self,
        workspace_dir: str,
        role_name: Optional[str] = None,
        dir_scope: str = "",
        repo_root: Optional[str] = None,
    ) -> None:
        """Locks non-writable directories in a workspace to 0o555 while preserving 0o755 on declared target directories.

        POSTCONDITIONS:
        - MUST resolve declared writable file patterns for role_name and dir_scope.
        - MUST retain 0o755 permissions on workspace_dir root, bin directory, and directories containing or leading to writable targets.
        - MUST set permissions to 0o555 on all other directories containing only read-only contracts or guides.
        """
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-22T13:50:00Z
# LAST_CHANGED: 2026-11-11T14:00:00Z
# CHANGE: Add dynamic workspace directory locking and unlocking operations
# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

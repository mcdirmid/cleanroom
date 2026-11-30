"""Low-level interface specification for pending."""

from typing import Optional, Protocol, Sequence
from support.lib.framework import operation, singleton_type
from support.lib.lifecycle import Singleton
from session import AgentSessionTier
import autofab_files_ext


@singleton_type("agent_session")
class WorkspacePendingManager(Singleton[AgentSessionTier], Protocol):
    """Tracks active pending tasks and buffer persistence within role workspaces."""

    @operation
    def get_pending_work(self, workspace_dir: str) -> Sequence[str]:
        """Reads target paths from local pending work buffer.

        POSTCONDITIONS:
        - When buffer file is present, MUST return list of pending target paths.
        - When buffer file is missing, MUST return an empty sequence.
        """
        ...

    @operation
    def clear_pending_work(self, workspace_dir: str) -> None:
        """Removes local pending work buffer file if present.

        POSTCONDITIONS:
        - MUST delete pending work file designated by autofab_files_ext from workspace directory.
        """
        ...

    @operation
    def set_pending_work(
        self,
        workspace_dir: str,
        targets: Sequence[str],
        assigned_at: Optional[str] = None,
    ) -> None:
        """Records pending target paths and optional round-start timestamp into local buffer file.

        POSTCONDITIONS:
        - When targets sequence is empty, MUST clear pending work buffer.
        - When targets sequence is non-empty, MUST serialize targets and assigned_at (defaulting to now) to pending work file designated by autofab_files_ext.
        """
        ...

    @operation
    def remove_pending_target(self, workspace_dir: str, submitted_target: str) -> None:
        """Removes a submitted target from local pending work buffer.

        POSTCONDITIONS:
        - MUST remove matching target from pending work file designated by autofab_files_ext.
        """
        ...

    @operation
    def is_pending_target_dirty(
        self,
        target_path: str,
        workspace_dir: str,
        main_root: Optional[str] = None,
        role_name: Optional[str] = None,
    ) -> bool:
        """Checks whether a pending target file is still dirty.

        POSTCONDITIONS:
        - MUST check in-band metadata dirty status across local workspace and main repository.
        - MUST resolve canonical lifecycle metadata from main repository when available.
        - MUST evaluate feedback role dependencies and star role dependencies as implicit role dependencies.
        - WHEN any star role dependency is modified, MUST return true.
        - MUST return true if target is missing, marked dirty, or has unacted feedback.
        """
        ...

    @operation
    def get_pending_target_reasons(
        self,
        target_path: str,
        workspace_dir: str,
        main_root: Optional[str] = None,
        role_name: Optional[str] = None,
    ) -> Sequence[str]:
        """Evaluates and returns reasons why a pending target is dirty, including unacted feedback.

        POSTCONDITIONS:
        - When pending target is missing from disk, MUST report missing source file.
        - When pending target contains unacted feedback, MUST report unacted feedback reasons.
        - When pending target is clean, MUST return an empty sequence.
        """
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:46Z
# LAST_CHANGED: 2026-10-31T02:00:00Z
# CHANGE: Add get_pending_target_reasons operation
# SPEC_QA_AUDIT: 2026-10-15T17:42:46Z
# --- END CLEANROOM METADATA ---

"""Low-level interface specification for sync."""

from dataclasses import dataclass
from typing import Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type
from support.lib.lifecycle import Singleton
from session import AgentSessionTier
import autofab_files_ext


@data_type
@dataclass(frozen=True)
class SyncResult:
    """Outcome of a synchronization operation.

    Args:
        pulled_files: Number of files pulled from main to workspace.
        harvested_files: Number of files harvested from workspace to main.
        stamped_audits: Sequence of target paths with attested audits.
        flushed_blames: Sequence of culprit paths receiving blame feedback.
    """

    pulled_files: int
    harvested_files: int
    stamped_audits: Sequence[str]
    flushed_blames: Sequence[str]


@singleton_type("agent_session")
class WorkspaceSynchronizer(Singleton[AgentSessionTier], Protocol):
    """Transfers files and in-band metadata between canonical repositories and role workspaces."""

    @operation
    def pull(
        self,
        workspace_dir: str,
        main_root: str,
        role_name: str,
        dir_scope: str,
        silent: bool = False,
        delete_missing: bool = True,
    ) -> int:
        """Pulls updated upstream contracts and source files into role workspace.

        POSTCONDITIONS:
        - MUST only pull files that have changed in the canonical main repository since the role workspace last pulled files from the canonical repository.
        - MUST never clobber local edits or modifications made by the subagent within the role workspace.
        - MUST copy newer upstream files into the role workspace.
        - MUST preserve 0o444 read-only permissions on upstream contracts.
        - WHEN copying files into the role workspace, MUST project metadata headers to only retain CHANGE and FEEDBACK fields while omitting LAST_CLEANED, LAST_CHANGED, and audit tags, and record baseline `code_hash` in `.autofab/pull_manifest.json`.
        - WHEN the workspace descriptor specifies `component_type == "interface"`, MUST exclude `*_impl*` and `*_ext*` files; WHEN `component_type == "implementation"`, MUST project non-impl files as read-only (`0o444`).
        - WHEN the role declares stub role dependencies, MUST synchronize read-only test
          stubs from companion specifications without copying implementation code.
        - MUST return the count of pulled files.
        """
        ...

    @operation
    def refresh_system_files(
        self,
        workspace_dir: str,
        main_root: str,
        role_name: str,
        dir_scope: str,
        silent: bool = False,
    ) -> int:
        """Refreshes non-parts system files from main into role workspace.

        POSTCONDITIONS:
        - MUST refresh non-parts system files from the canonical main repository into the
          role workspace.
        - MUST leave writable targets unmodified.
        - MUST enforce read-only test stub integrity for stub role dependencies.
        - MUST scope workspace tool configurations to the role workspace boundaries.
        - MUST return the count of refreshed files.
        """
        ...

    @operation
    def harvest(
        self,
        workspace_dir: str,
        main_root: str,
        role_name: str,
        dir_scope: str,
    ) -> SyncResult:
        """Harvests modified targets, stamps audits, and flushes blame back to main.

        POSTCONDITIONS:
        - MUST scan writable target files to identify modified content against baseline code hashes in `.autofab/pull_manifest.json`.
        - MUST validate canonical main target baselines against workspace baseline hashes
          before committing harvested files.
        - MUST copy validated target files into the canonical main repository.
        - MUST update in-band clean timestamps on committed targets.
        - WHEN the role is an auditor role, MUST stamp role audits on verified targets in
          the canonical main repository.
        - MUST flush buffered blame feedback into culprit files in the canonical main
          repository.
        """
        ...

    @operation
    def flush_blame_buffer(
        self, workspace_dir: str, main_root: str
    ) -> Sequence[str]:
        """Flushes buffered blame feedback entries from workspace into main.

        POSTCONDITIONS:
        - WHEN the role workspace contains the blame buffer file designated by autofab_files_ext,
          MUST parse buffered blame entries.
        - MUST append unacted feedback to culprit files in the canonical main repository.
        - MUST remove the blame buffer file designated by autofab_files_ext upon successful
          application.
        - MUST return the sequence of culprit file paths receiving appended feedback.
        """
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-11-05T11:45:00Z
# CHANGE: Pull upstream files only when changed since last pull and prevent clobbering subagent edits
# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

"""Unit tests for sync_impl."""

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional
from support.lib.lifecycle import LifecycleTestCase, enter_phase
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.metadata.lib import src_metadata
from autofab.parts.workspace.lib import (
    provision,
    role_registry,
    sync,
    sync_impl,
)
from support.lib import app_info


def _parse_metadata_text(content: str) -> Optional[src_metadata.FileMetadata]:
    """Parses an in-band metadata header from text."""
    lines = content.splitlines()
    in_header = False
    found = False
    values: Dict[str, str] = {}
    for raw in lines:
        stripped = raw.strip()
        if (
            stripped.startswith("# --- CLEANROOM METADATA ---")
            or stripped.startswith("# --- AUTOFAB METADATA ---")
            or stripped.startswith("<!-- CLEANROOM METADATA")
            or stripped.startswith("<!-- AUTOFAB METADATA")
        ):
            in_header = True
            found = True
            continue
        if (
            stripped.startswith("# --- END CLEANROOM METADATA ---")
            or stripped.startswith("# --- END AUTOFAB METADATA ---")
            or stripped == "-->"
        ):
            break
        if not in_header:
            continue
        cleaned = stripped.lstrip("#").strip()
        if ":" in cleaned:
            key, _, value = cleaned.partition(":")
            values[key.strip().upper()] = value.strip()
    if not found:
        return None
    audits: Dict[str, str] = {}
    for key, value in values.items():
        if key.endswith("_AUDIT"):
            audits[key] = value
            audits[key[: -len("_AUDIT")].lower()] = value
    return src_metadata.FileMetadata(
        last_cleaned=values.get("LAST_CLEANED"),
        last_changed=values.get("LAST_CHANGED"),
        change_summary=values.get("CHANGE", ""),
        feedback=[values["FEEDBACK"]] if "FEEDBACK" in values else [],
        audits=audits,
        dirty=values.get("DIRTY"),
    )


def _find_metadata_bounds(lines: List[str], is_html: bool) -> Optional[tuple[int, int]]:
    if is_html:
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("<!--") and (
                "CLEANROOM METADATA" in stripped or "AUTOFAB METADATA" in stripped
            ):
                for i in range(idx, len(lines)):
                    if "-->" in lines[i]:
                        return (idx, i)
                return None
        return None
    for idx, line in enumerate(lines):
        if line.strip() in (
            "# --- CLEANROOM METADATA ---",
            "# --- AUTOFAB METADATA ---",
        ):
            for i in range(idx + 1, len(lines)):
                if lines[i].strip() in (
                    "# --- END CLEANROOM METADATA ---",
                    "# --- END AUTOFAB METADATA ---",
                ):
                    return (idx, i)
            return None
    return None


class FakeSourceMetadataCoordinator:
    """Test double implementing the declared SourceMetadataCoordinator interface."""

    tier = agent_session.agent_session

    def __init__(self) -> None:
        self.updated: List[tuple] = []
        self.stamped: List[tuple] = []
        self.appended: List[tuple] = []

    def extract_metadata_from_text(
        self, content: str, filename_or_ext: str
    ) -> Optional[src_metadata.FileMetadata]:
        return _parse_metadata_text(content)

    def extract_metadata(
        self, file_path: Path | str
    ) -> Optional[src_metadata.FileMetadata]:
        p = Path(file_path)
        if not p.is_file():
            return None
        try:
            content = p.read_text(encoding="utf-8")
            return self.extract_metadata_from_text(content, p.name)
        except OSError:
            return None

    def extract_code_body(self, content: str, filename_or_ext: str) -> str:
        is_html = filename_or_ext.endswith(".md")
        lines = content.splitlines()
        bounds = _find_metadata_bounds(lines, is_html)
        if bounds is None:
            body_lines = lines
        else:
            start, end = bounds
            body_lines = lines[:start] + lines[end + 1 :]
        return "\n".join(body_lines).strip()

    def compute_code_hash(self, content: str, filename_or_ext: str) -> str:
        body = self.extract_code_body(content, filename_or_ext)
        return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]

    def compute_file_code_hash(self, file_path: Path | str) -> Optional[str]:
        p = Path(file_path)
        if not p.is_file():
            return None
        try:
            content = p.read_text(encoding="utf-8")
            return self.compute_code_hash(content, p.name)
        except OSError:
            return None

    def is_code_modified(
        self, file_path: Path | str, workspace_root: Optional[Path | str] = None
    ) -> bool:
        p = Path(file_path)
        if not p.is_file():
            return True
        ws = Path(workspace_root).resolve() if workspace_root else None
        manifest_path: Optional[Path] = None
        if ws is not None:
            cand = ws / ".autofab" / "pull_manifest.json"
            if cand.is_file():
                manifest_path = cand
        else:
            curr = p.resolve().parent
            while True:
                cand = curr / ".autofab" / "pull_manifest.json"
                if cand.is_file():
                    ws = curr
                    manifest_path = cand
                    break
                if curr.parent == curr:
                    break
                curr = curr.parent
        if manifest_path is None or ws is None:
            return True
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return True
        entries = data.get("files") if isinstance(data.get("files"), dict) else data
        rel_from_ws = os.path.relpath(p.resolve(), ws).replace("\\", "/")
        entry = entries.get(rel_from_ws)
        if entry is None:
            for k, v in entries.items():
                if isinstance(k, str) and rel_from_ws.endswith("/" + k):
                    entry = v
                    break
        baseline = entry.get("code_hash") if isinstance(entry, dict) else None
        if not baseline:
            return True
        return self.compute_file_code_hash(p) != baseline

    def is_metadata_altered(
        self, original_content: str, new_content: str, filename_or_ext: str
    ) -> bool:
        is_html = filename_or_ext.endswith(".md")
        orig_bounds = _find_metadata_bounds(original_content.splitlines(), is_html)
        new_bounds = _find_metadata_bounds(new_content.splitlines(), is_html)
        if orig_bounds is not None:
            if new_bounds is None:
                return True
            orig_meta = original_content.splitlines()[
                orig_bounds[0] : orig_bounds[1] + 1
            ]
            new_meta = new_content.splitlines()[new_bounds[0] : new_bounds[1] + 1]
            return orig_meta != new_meta
        return new_bounds is not None

    def rewrite_metadata_in_text(
        self,
        content: str,
        filename_or_ext: str,
        last_cleaned: Optional[str] = None,
        clear_last_cleaned: bool = False,
        last_changed: Optional[str] = None,
        change_summary: Optional[str] = None,
        clear_feedback: bool = False,
        append_feedback: Optional[str] = None,
        audits: Optional[Dict[str, str]] = None,
        clear_audits: bool = False,
        stamp_audit: Optional[str] = None,
        dirty: Optional[str] = None,
        clear_dirty: bool = False,
    ) -> str:
        is_html = filename_or_ext.endswith(".md")
        lines = content.splitlines()
        bounds = _find_metadata_bounds(lines, is_html)

        existing_meta = (
            src_metadata.parse_metadata_content(lines[bounds[0] : bounds[1] + 1])
            if bounds is not None
            else src_metadata.FileMetadata(
                last_cleaned=None,
                last_changed=None,
                change_summary="",
                feedback=[],
                audits={},
            )
        )

        if clear_last_cleaned:
            new_last_cleaned: Optional[str] = None
        elif last_cleaned is not None:
            new_last_cleaned = last_cleaned
        else:
            new_last_cleaned = existing_meta.last_cleaned

        new_last_changed = (
            last_changed if last_changed is not None else existing_meta.last_changed
        )
        new_change = (
            change_summary
            if change_summary is not None
            else existing_meta.change_summary
        )

        if clear_feedback:
            new_feedback: List[str] = []
        else:
            new_feedback = list(existing_meta.feedback)

        if append_feedback:
            new_feedback.append(append_feedback)

        if clear_audits:
            new_audits: Dict[str, str] = {}
        elif audits is not None:
            new_audits = dict(audits)
        else:
            new_audits = dict(existing_meta.audits)

        if stamp_audit:
            role_upper = stamp_audit.upper().strip()
            tag = role_upper if role_upper.endswith("_AUDIT") else f"{role_upper}_AUDIT"
            new_audits[tag] = src_metadata.current_utc_timestamp()

        if clear_dirty:
            new_dirty: Optional[str] = None
        elif dirty is not None:
            new_dirty = dirty
        else:
            new_dirty = existing_meta.dirty

        new_meta = src_metadata.FileMetadata(
            last_cleaned=new_last_cleaned,
            last_changed=new_last_changed,
            change_summary=new_change,
            feedback=new_feedback,
            audits=new_audits,
            dirty=new_dirty,
        )

        new_block_lines = src_metadata.format_metadata_block(new_meta, is_html)

        if bounds is not None:
            start, end = bounds
            body_lines = lines[:start] + lines[end + 1 :]
        else:
            body_lines = list(lines)

        while body_lines and not body_lines[-1].strip():
            body_lines.pop()

        if bounds is not None and bounds[0] == 0:
            while body_lines and not body_lines[0].strip():
                body_lines.pop(0)

        if body_lines:
            result_lines = body_lines + [""] + new_block_lines
        else:
            result_lines = new_block_lines

        trailing_newline = content.endswith("\n") or not content
        res = "\n".join(result_lines)
        if trailing_newline and not res.endswith("\n"):
            res += "\n"
        return res

    def update_metadata(
        self,
        file_path: Path | str,
        last_cleaned: Optional[str] = None,
        clear_last_cleaned: bool = False,
        last_changed: Optional[str] = None,
        change_summary: Optional[str] = None,
        clear_feedback: bool = False,
        append_feedback: Optional[str] = None,
        audits: Optional[Dict[str, str]] = None,
        clear_audits: bool = False,
        stamp_audit: Optional[str] = None,
        dirty: Optional[str] = None,
        clear_dirty: bool = False,
    ) -> None:
        self.updated.append(
            (
                str(file_path),
                {
                    "last_cleaned": last_cleaned,
                    "clear_last_cleaned": clear_last_cleaned,
                    "last_changed": last_changed,
                    "change_summary": change_summary,
                    "clear_feedback": clear_feedback,
                    "append_feedback": append_feedback,
                    "audits": audits,
                    "clear_audits": clear_audits,
                    "stamp_audit": stamp_audit,
                    "dirty": dirty,
                    "clear_dirty": clear_dirty,
                },
            )
        )
        p = Path(file_path)
        if p.is_file():
            content = p.read_text(encoding="utf-8")
        else:
            content = ""
        updated = self.rewrite_metadata_in_text(
            content=content,
            filename_or_ext=p.name,
            last_cleaned=last_cleaned,
            clear_last_cleaned=clear_last_cleaned,
            last_changed=last_changed,
            change_summary=change_summary,
            clear_feedback=clear_feedback,
            append_feedback=append_feedback,
            audits=audits,
            clear_audits=clear_audits,
            stamp_audit=stamp_audit,
            dirty=dirty,
            clear_dirty=clear_dirty,
        )
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(updated, encoding="utf-8")

    def delete_last_cleaned(self, file_path: Path | str) -> None:
        self.update_metadata(file_path, clear_last_cleaned=True)

    def mark_dirty(self, file_path: Path | str, reason: str = "manual dirty") -> None:
        now = src_metadata.current_utc_timestamp()
        self.update_metadata(file_path, dirty=reason, last_cleaned=now)

    def mark_clean(
        self, file_path: Path | str, default_change: str = "new file"
    ) -> None:
        p = Path(file_path)
        existing = self.extract_metadata(p)
        now = src_metadata.current_utc_timestamp()
        last_changed = (
            existing.last_changed if (existing and existing.last_changed) else now
        )
        change_summary = (
            existing.change_summary
            if (existing and existing.change_summary)
            else default_change
        )
        self.update_metadata(
            p,
            last_cleaned=now,
            last_changed=last_changed,
            change_summary=change_summary,
            clear_feedback=True,
            clear_dirty=True,
        )

    def record_change(
        self,
        file_path: Path | str,
        change_description: str,
    ) -> None:
        now = src_metadata.current_utc_timestamp()
        self.update_metadata(
            file_path,
            last_cleaned=now,
            last_changed=now,
            change_summary=change_description,
            clear_feedback=True,
            clear_audits=True,
            clear_dirty=True,
        )

    def append_feedback(
        self, file_path: Path | str, explanation: str, sender: str = "user"
    ) -> None:
        self.appended.append((str(file_path), explanation, sender))
        now = src_metadata.current_utc_timestamp()
        clean_entry = re.sub(r"^\[.*?\]:\s*", "", explanation.strip())
        self.update_metadata(file_path, append_feedback=clean_entry, last_cleaned=now)

    def stamp_audit(self, file_path: Path | str, role_name: str) -> None:
        self.stamped.append((str(file_path), role_name))
        now = src_metadata.current_utc_timestamp()
        self.update_metadata(
            file_path,
            last_cleaned=now,
            stamp_audit=role_name,
        )

    def clear_audits(self, file_path: Path | str) -> None:
        self.update_metadata(file_path, clear_audits=True)


class FakeWorkspaceRegistry:
    """Test double implementing the declared WorkspaceRegistry interface."""

    tier = agent_session.agent_session

    def __init__(self, roles) -> None:
        self.roles = list(roles)
        self.default_root = os.getcwd()
        self.descriptors: List[role_registry.WorkspaceDescriptor] = []

    def discover_repository_root(self, start_dir=None) -> str:
        return start_dir or self.default_root

    def resolve_role_definition(
        self, role_name_or_address, repo_root=None, dir_scope=None
    ) -> role_registry.RoleDefinition:
        name = str(role_name_or_address).split(":")[-1].split("#")[0].strip().lower()
        for role in self.roles:
            if role.role_name == name:
                return role
        raise KeyError(f"Role not found: {role_name_or_address}")

    def list_roles(self, repo_root=None, dir_scope=None):
        return list(self.roles)

    def compute_workspace_dir(
        self, role_name, dir_scope, repo_root=None, custom_dest=None, component_type=None
    ) -> str:
        if custom_dest:
            return custom_dest
        raw = f"{role_name}_{component_type}_{dir_scope}" if component_type else f"{role_name}_{dir_scope}"
        folder = raw.replace('/', '_')
        return os.path.join(repo_root or self.default_root, folder)

    def record_workspace(self, descriptor, repo_root=None) -> None:
        self.descriptors.append(descriptor)

    def unregister_workspace(self, workspace_dir, repo_root=None) -> bool:
        before = len(self.descriptors)
        self.descriptors = [
            d for d in self.descriptors if d.workspace_dir != workspace_dir
        ]
        return len(self.descriptors) != before

    def load_active_workspaces(self, repo_root=None):
        return list(self.descriptors)


class FakeWorkspaceProvisioner:
    """Test double implementing the declared WorkspaceProvisioner interface."""

    tier = agent_session.agent_session

    def __init__(self, registry: Optional[FakeWorkspaceRegistry] = None) -> None:
        self.registry = registry

    def copy_file_with_permissions(
        self, src: str, dst: str, readonly: bool = False, executable: bool = False
    ) -> None:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            try:
                os.chmod(dst, 0o644)
            except OSError:
                pass
        shutil.copy2(src, dst)
        mode = (
            (0o555 if readonly else 0o755)
            if executable
            else (0o444 if readonly else 0o644)
        )
        try:
            os.chmod(dst, mode)
        except OSError:
            pass

    def write_file_with_permissions(
        self, dst: str, content: str, readonly: bool = False, executable: bool = False
    ) -> None:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            try:
                os.chmod(dst, 0o644)
            except OSError:
                pass
        with open(dst, "w", encoding="utf-8") as f:
            f.write(content)
        mode = 0o555 if executable else (0o444 if readonly else 0o644)
        try:
            os.chmod(dst, mode)
        except OSError:
            pass

    def deploy_runner_zipapps(self, bin_dir: str) -> None:
        os.makedirs(bin_dir, exist_ok=True)

    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> None:
        agents_f = os.path.join(workspace_dir, "AGENTS.md")
        content = (
            f"# AGENTS for {role_name}\n"
            "## Contamination Tripwire (Poison Pill)\n"
            "CRITICAL CONTAMINATION: I read a file outside my assigned role workspace\n"
            "## In-Workspace Execution & Permitted Commands\n"
            f"## Mandatory {app_info.APP_TITLE} Workflow Binaries\n"
            "bin/fail\n"
            "## Acting on Blame & Feedback\n"
            "## Unresolvable Impasse & Failure Protocol\n"
        )
        if role_name == "qa":
            content += (
                "## Delivering Blame & Feedback (Auditor Role Requirements)\n"
                "# CHANGE:\n"
                "NEVER recycle identical blame critiques\n"
            )
        self.write_file_with_permissions(agents_f, content)

    def sync_test_stubs(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> int:
        count = 0
        ws_scope = os.path.join(workspace_dir, dir_scope)
        ws_parts = os.path.join(ws_scope, "parts")
        if os.path.isdir(ws_parts):
            for part in os.listdir(ws_parts):
                p_dir = os.path.join(ws_parts, part, "lib")
                if os.path.isdir(p_dir):
                    for fn in os.listdir(p_dir):
                        if fn.endswith(".py"):
                            stub_f = os.path.join(p_dir, fn)
                            self.write_file_with_permissions(
                                stub_f,
                                f"# {app_info.get_stub_marker()}: {fn}\nraise NotImplementedError()\n",
                                readonly=True,
                            )
                            count += 1
        return count

    def commission(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        reset: bool = False,
        model: Optional[str] = None,
    ) -> role_registry.WorkspaceDescriptor:
        raise NotImplementedError()

    def unlock_workspace_directories(self, workspace_dir: str) -> None:
        pass

    def lock_workspace_directories(
        self,
        workspace_dir: str,
        role_name: Optional[str] = None,
        dir_scope: str = "",
        repo_root: Optional[str] = None,
    ) -> None:
        pass


def _make_roles():
    low_role = role_registry.RoleDefinition(
        role_name="low",
        guide_path="guides/low.md",
        writable_file_patterns=["low/*.pyi", "**/low/*.pyi"],
        readonly_file_patterns=[],
        feedback_role_deps=[],
        src_pattern="{unit_dir}/low/{unit_name}.pyi",
    )
    lib_role = role_registry.RoleDefinition(
        role_name="lib",
        guide_path="guides/lib.md",
        writable_file_patterns=["lib/*.py", "**/lib/*.py"],
        readonly_file_patterns=["low/*.pyi", "**/low/*.pyi"],
        feedback_role_deps=[],
        role_deps=["low"],
        star_role_deps=["low"],
        src_pattern="{unit_dir}/lib/{unit_name}.py",
    )
    test_role = role_registry.RoleDefinition(
        role_name="test",
        guide_path="guides/test.md",
        writable_file_patterns=["tests/*.py", "**/tests/*.py"],
        readonly_file_patterns=["low/*.pyi", "**/low/*.pyi"],
        feedback_role_deps=[],
        role_deps=["low"],
        stub_role_deps=["lib"],
        src_pattern="{unit_dir}/tests/{unit_name}_test.py",
    )
    qa_role = role_registry.RoleDefinition(
        role_name="qa",
        guide_path="guides/qa.md",
        writable_file_patterns=[],
        readonly_file_patterns=["low/*.pyi", "lib/*.py", "tests/*.py"],
        feedback_role_deps=["lib", "test"],
        audit_tag="QA_AUDIT",
    )
    return [low_role, lib_role, test_role, qa_role]


class WorkspaceSyncImplTest(LifecycleTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ws_registry = FakeWorkspaceRegistry(_make_roles())
        self.registry.register_instance(
            self.ws_registry,
            keys=[
                role_registry.WorkspaceRegistry,
            ],
            tier=agent_session.agent_session,
        )
        self.src_meta = FakeSourceMetadataCoordinator()
        self.registry.register_instance(
            self.src_meta,
            keys=[
                src_metadata.SourceMetadataCoordinator,
            ],
            tier=agent_session.agent_session,
        )
        self.provisioner = FakeWorkspaceProvisioner(self.ws_registry)
        self.registry.register_instance(
            self.provisioner,
            keys=[
                provision.WorkspaceProvisioner,
            ],
            tier=agent_session.agent_session,
        )
        self.synchronizer = sync_impl.WorkspaceSynchronizer()
        self.registry.register_instance(
            self.synchronizer,
            keys=[
                sync.WorkspaceSynchronizer,
                sync_impl.WorkspaceSynchronizer,
            ],
            tier=agent_session.agent_session,
        )
        self.phase_cm = enter_phase(agent_session.agent_session, registry=self.registry)

        self.phase_cm.__enter__()

    def tearDown(self) -> None:
        self.phase_cm.__exit__(None, None, None)

    def test_pull_and_harvest(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            # Set up main files
            main_lib = os.path.join(main_root, "scope", "lib")
            os.makedirs(main_lib, exist_ok=True)
            main_target = os.path.join(main_lib, "sample.py")
            with open(main_target, "w", encoding="utf-8") as f:
                f.write("# sample target\n")

            pulled = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled, 1)

            ws_target = os.path.join(ws_dir, "scope", "lib", "sample.py")
            self.assertTrue(os.path.isfile(ws_target))

            # Modify in workspace
            with open(ws_target, "w", encoding="utf-8") as f:
                f.write("# modified in workspace\n")

            res = self.synchronizer.harvest(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(res.harvested_files, 1)

            with open(main_target, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("modified in workspace", content)

    def test_flush_blame_buffer(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            culprit_dir = os.path.join(main_root, "scope", "low")
            os.makedirs(culprit_dir, exist_ok=True)
            culprit_file = os.path.join(culprit_dir, "sample.pyi")
            with open(culprit_file, "w", encoding="utf-8") as f:
                f.write('"""Sample contract."""\n')

            blame_buf = os.path.join(ws_dir, app_info.DEFAULT_BLAME_BUFFER_FILE)
            with open(blame_buf, "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "target": "scope/low/sample.pyi",
                            "explanation": "Type mismatch in return type",
                            "blamed_by": "lib",
                        }
                    ],
                    f,
                )

            flushed = self.synchronizer.flush_blame_buffer(ws_dir, main_root)
            self.assertEqual(len(flushed), 1)

            # Requirement: MUST append unacted feedback to culprit files in the canonical repository.
            self.assertTrue(
                any(
                    path.endswith(os.path.join("scope", "low", "sample.pyi"))
                    and "Type mismatch" in explanation
                    for path, explanation, _sender in self.src_meta.appended
                ),
                f"Expected blame feedback appended to the culprit file: {self.src_meta.appended}",
            )
            # The consumed blame buffer is deleted after every entry is applied.
            self.assertFalse(os.path.exists(blame_buf))

    def test_refresh_system_files_decoupled_configuration(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            # Set up files in main
            with open(
                os.path.join(main_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\nreadme = 'README.md'\n")
            with open(
                os.path.join(main_root, app_info.DEFAULT_ROLES_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(
                    "[methodology]\nname = 'python'\n\n"
                    "[roles.lib]\nname = 'lib'\nsrc_pattern = '{unit_dir}/lib/{unit_name}.py'\n"
                    "star_role_deps = ['low']\n\n"
                    "[roles.qa]\nname = 'qa'\naudit_tag = 'QA_AUDIT'\nguide_path = 'guides/qa.md'\n"
                )
            support_lib_dir = os.path.join(main_root, "scope", "support", "lib")
            os.makedirs(support_lib_dir, exist_ok=True)
            with open(
                os.path.join(support_lib_dir, "lifecycle.py"), "w", encoding="utf-8"
            ) as f:
                f.write("# lifecycle runtime\n")
            with open(os.path.join(main_root, "notes.txt"), "w", encoding="utf-8") as f:
                f.write("# notes\n")
            with open(
                os.path.join(main_root, "pyrightconfig.json"), "w", encoding="utf-8"
            ) as f:
                f.write("{}\n")

            os.makedirs(os.path.join(ws_dir, "bin"), exist_ok=True)
            self.ws_registry.default_root = main_root
            refreshed = self.synchronizer.refresh_system_files(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertGreater(refreshed, 0)
            self.assertTrue(os.path.isfile(os.path.join(ws_dir, "pyproject.toml")))
            with open(
                os.path.join(ws_dir, "pyproject.toml"), "r", encoding="utf-8"
            ) as f:
                self.assertNotIn("readme =", f.read())
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, app_info.DEFAULT_ROLES_FILE))
            )
            self.assertTrue(
                os.path.isfile(os.path.join(ws_dir, "support", "lib", "lifecycle.pyc"))
            )
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, "support", "lib", "lifecycle.py"))
            )
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "notes.txt")))
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "pyrightconfig.json")))
            agents_md = os.path.join(ws_dir, "AGENTS.md")
            self.assertTrue(os.path.isfile(agents_md))
            with open(agents_md, "r", encoding="utf-8") as f:
                agents_text = f.read()
            self.assertIn("## Contamination Tripwire (Poison Pill)", agents_text)
            self.assertIn(
                "CRITICAL CONTAMINATION: I read a file outside my assigned role workspace",
                agents_text,
            )
            self.assertIn("## In-Workspace Execution & Permitted Commands", agents_text)
            self.assertIn(
                f"## Mandatory {app_info.APP_TITLE} Workflow Binaries", agents_text
            )
            self.assertIn("bin/fail", agents_text)
            self.assertIn("## Acting on Blame & Feedback", agents_text)
            self.assertIn("## Unresolvable Impasse & Failure Protocol", agents_text)

            qa_ws_dir = tempfile.mkdtemp()
            try:
                os.makedirs(os.path.join(qa_ws_dir, "bin"), exist_ok=True)
                refreshed_qa = self.synchronizer.refresh_system_files(
                    workspace_dir=qa_ws_dir,
                    main_root=main_root,
                    role_name="qa",
                    dir_scope="scope",
                )
                self.assertGreater(refreshed_qa, 0)
                qa_agents_md = os.path.join(qa_ws_dir, "AGENTS.md")
                self.assertTrue(os.path.isfile(qa_agents_md))
                with open(qa_agents_md, "r", encoding="utf-8") as f:
                    qa_agents_text = f.read()
                self.assertIn(
                    "## Delivering Blame & Feedback (Auditor Role Requirements)",
                    qa_agents_text,
                )
                self.assertIn("# CHANGE:", qa_agents_text)
                self.assertIn("NEVER recycle identical blame critiques", qa_agents_text)
            finally:
                shutil.rmtree(qa_ws_dir, ignore_errors=True)

    def test_pull_updates_unmodified_writable_target_and_ensures_perms(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_scope = os.path.join(main_root, "scope")
            ws_scope = os.path.join(ws_dir, "scope")
            os.makedirs(os.path.join(main_scope, "lib"), exist_ok=True)
            os.makedirs(os.path.join(ws_scope, "lib"), exist_ok=True)

            main_target = os.path.join(main_scope, "lib", "unit.py")
            ws_target = os.path.join(ws_scope, "lib", "unit.py")

            content_clean = (
                "# --- CLEANROOM METADATA ---\n"
                "# LAST_CLEANED: 2026-10-07T00:00:00Z\n"
                "# LAST_CHANGED: 2026-10-07T00:00:00Z\n"
                "# CHANGE: Initial unit\n"
                "# --- END CLEANROOM METADATA ---\n"
                "x = 1\n"
            )
            with open(main_target, "w", encoding="utf-8") as f:
                f.write(content_clean)

            pulled = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled, 1)

            with open(ws_target, "r", encoding="utf-8") as f:
                ws_content = f.read()
            self.assertNotIn("CHANGE:", ws_content)
            self.assertNotIn("CHANGES:", ws_content)
            self.assertNotIn("CODE_HASH:", ws_content)
            self.assertNotIn("LAST_CLEANED:", ws_content)
            self.assertNotIn("LAST_CHANGED:", ws_content)

            os.chmod(ws_target, 0o444)

            # The canonical file carries unacted feedback that pull must propagate.
            content_feedback = (
                "# --- CLEANROOM METADATA ---\n"
                "# LAST_CLEANED: 2026-10-07T00:00:00Z\n"
                "# LAST_CHANGED: 2026-10-07T00:00:00Z\n"
                "# CHANGE: Initial unit\n"
                "# FEEDBACK:\n"
                "# - Fix unit logic\n"
                "# --- END CLEANROOM METADATA ---\n"
                "x = 1\n"
            )
            with open(main_target, "w", encoding="utf-8") as f:
                f.write(content_feedback)

            pulled = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled, 1)

            with open(ws_target, "r", encoding="utf-8") as f:
                ws_content = f.read()
            self.assertIn("Fix unit logic", ws_content)
            self.assertNotIn("CODE_HASH:", ws_content)
            self.assertNotIn("LAST_CLEANED:", ws_content)

            st = os.stat(ws_target)
            self.assertTrue(bool(st.st_mode & stat.S_IWUSR))

    def test_pull_deletes_files_missing_in_main(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_scope = os.path.join(main_root, "scope")
            ws_scope = os.path.join(ws_dir, "scope")
            os.makedirs(os.path.join(main_scope, "lib"), exist_ok=True)
            os.makedirs(os.path.join(ws_scope, "lib"), exist_ok=True)

            old_file = os.path.join(ws_scope, "lib", "deleted.py")
            with open(old_file, "w", encoding="utf-8") as f:
                f.write("# deleted file\n")

            ws_init = os.path.join(ws_scope, "__init__.py")
            with open(ws_init, "w", encoding="utf-8") as f:
                f.write("")

            self.assertTrue(os.path.isfile(old_file))
            self.assertTrue(os.path.isfile(ws_init))

            self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )

            self.assertFalse(os.path.exists(old_file))
            self.assertFalse(os.path.exists(ws_init))

    def test_pull_synchronizes_and_replaces_stub_dependencies(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            part_dir = os.path.join(main_root, "scope", "parts", "sample")
            os.makedirs(os.path.join(part_dir, "low"), exist_ok=True)
            os.makedirs(os.path.join(part_dir, "lib"), exist_ok=True)

            spec_f = os.path.join(part_dir, "low", "config.pyi")
            with open(spec_f, "w", encoding="utf-8") as f:
                f.write("def get_config() -> str: ...\n")

            real_f = os.path.join(part_dir, "lib", "config.py")
            with open(real_f, "w", encoding="utf-8") as f:
                f.write("def get_config() -> str:\n    return 'secret_main_code'\n")

            with open(
                os.path.join(main_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\n")
            with open(
                os.path.join(main_root, app_info.DEFAULT_ROLES_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(
                    "[roles.low]\nname = 'low'\nsrc_pattern = '{unit_dir}/low/{unit_name}.pyi'\n\n"
                    "[roles.lib]\nname = 'lib'\nsrc_pattern = '{unit_dir}/lib/{unit_name}.py'\n"
                    "role_deps = ['low']\n\n"
                    "[roles.test]\nname = 'test'\nsrc_pattern = '{unit_dir}/tests/{unit_name}_test.py'\n"
                    "role_deps = ['low']\nstub_role_deps = ['lib']\n"
                )

            # In workspace, create a leaked real implementation file
            ws_part = os.path.join(ws_dir, "scope", "parts", "sample", "lib")
            os.makedirs(ws_part, exist_ok=True)
            ws_stub = os.path.join(ws_part, "config.py")
            with open(ws_stub, "w", encoding="utf-8") as f:
                f.write("class LeakedCalculator:\n    pass\n")

            pulled = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="test",
                dir_scope="scope",
            )
            self.assertGreaterEqual(pulled, 1)

            with open(ws_stub, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn(app_info.get_stub_marker(), content)
            self.assertIn("NotImplementedError", content)
            self.assertNotIn("LeakedCalculator", content)
            self.assertNotIn("secret_main_code", content)
            mode = os.stat(ws_stub).st_mode
            self.assertFalse(bool(mode & stat.S_IWUSR))

    def test_harvest_strips_code_hash_in_main_and_refreshes_ws_hash(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_lib = os.path.join(main_root, "scope", "parts", "sample", "lib")
            ws_lib = os.path.join(ws_dir, "scope", "parts", "sample", "lib")
            os.makedirs(main_lib, exist_ok=True)
            os.makedirs(ws_lib, exist_ok=True)

            main_target = os.path.join(main_lib, "sample.py")
            ws_target = os.path.join(ws_lib, "sample.py")

            main_content = (
                "# --- CLEANROOM METADATA ---\n"
                "# LAST_CLEANED: 2026-10-15T17:42:47Z\n"
                "# LAST_CHANGED: 2026-10-14T17:45:00Z\n"
                "# CHANGE: Initial implementation\n"
                "# --- END CLEANROOM METADATA ---\n"
                "x = 1\n"
            )
            with open(main_target, "w", encoding="utf-8") as f:
                f.write(main_content)

            pulled = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled, 1)

            with open(ws_target, "r", encoding="utf-8") as f:
                ws_content = f.read()
            self.assertNotIn("CODE_HASH:", ws_content)
            self.assertNotIn("LAST_CLEANED:", ws_content)
            self.assertNotIn("LAST_CHANGED:", ws_content)
            manifest_path = os.path.join(ws_dir, ".autofab", "pull_manifest.json")
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest1 = json.load(f)
            entries1 = manifest1.get("files", manifest1)
            old_code_hash = entries1["parts/sample/lib/sample.py"]["code_hash"]

            with open(ws_target, "w", encoding="utf-8") as f:
                f.write(ws_content.replace("x = 1", "x = 42"))

            res = self.synchronizer.harvest(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(res.harvested_files, 1)

            with open(main_target, "r", encoding="utf-8") as f:
                mf_content = f.read()
            self.assertIn("x = 42", mf_content)
            self.assertIn("LAST_CLEANED:", mf_content)
            self.assertIn("LAST_CHANGED:", mf_content)
            self.assertNotIn("CODE_HASH:", mf_content)

            with open(ws_target, "r", encoding="utf-8") as f:
                wf_content = f.read()
            self.assertIn("x = 42", wf_content)
            self.assertNotIn("CODE_HASH:", wf_content)
            self.assertNotIn("LAST_CLEANED:", wf_content)
            self.assertNotIn("LAST_CHANGED:", wf_content)
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest2 = json.load(f)
            entries2 = manifest2.get("files", manifest2)
            new_code_hash = entries2["parts/sample/lib/sample.py"]["code_hash"]
            self.assertNotEqual(old_code_hash, new_code_hash)

    def test_pull_only_pulls_changed_files_and_preserves_subagent_edits(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_scope = os.path.join(main_root, "scope")
            ws_scope = os.path.join(ws_dir, "scope")
            os.makedirs(os.path.join(main_scope, "lib"), exist_ok=True)
            os.makedirs(os.path.join(main_scope, "low"), exist_ok=True)

            main_lib = os.path.join(main_scope, "lib", "unit.py")
            main_low = os.path.join(main_scope, "low", "unit.pyi")
            with open(main_lib, "w", encoding="utf-8") as f:
                f.write(
                    "# --- CLEANROOM METADATA ---\n# CHANGE: initial\n# --- END CLEANROOM METADATA ---\ndef foo(): return 1\n"
                )
            with open(main_low, "w", encoding="utf-8") as f:
                f.write("def foo() -> int: ...\n")

            # First pull materializes both files into workspace
            pulled1 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled1, 2)

            ws_lib = os.path.join(ws_scope, "lib", "unit.py")
            ws_low = os.path.join(ws_scope, "low", "unit.pyi")
            self.assertTrue(os.path.isfile(ws_lib))
            self.assertTrue(os.path.isfile(ws_low))

            # Second pull without changes in main pulls 0 files
            pulled2 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled2, 0)

            # Subagent edits ws_lib (writable file) in role workspace
            with open(ws_lib, "w", encoding="utf-8") as f:
                f.write(
                    "# --- CLEANROOM METADATA ---\n# CHANGE: subagent edit\n# --- END CLEANROOM METADATA ---\ndef foo(): return 999\n"
                )

            # Subagent also modifies ws_low (read-only spec in this role)
            os.chmod(ws_low, 0o644)
            with open(ws_low, "w", encoding="utf-8") as f:
                f.write("# subagent comment\ndef foo() -> int: ...\n")
            os.chmod(ws_low, 0o444)

            # Call pull again (simulating check_files or get_work call). Main has NOT changed.
            pulled3 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled3, 0)

            # Both files MUST retain subagent edits without being reverted!
            with open(ws_lib, "r", encoding="utf-8") as f:
                content_lib = f.read()
            self.assertIn("return 999", content_lib)
            self.assertIn("CHANGE: subagent edit", content_lib)

            with open(ws_low, "r", encoding="utf-8") as f:
                content_low = f.read()
            self.assertIn("# subagent comment", content_low)

            # Now upstream updates main_low (e.g. after blame/fix in main).
            # Even though ws_low was modified locally (e.g. by blame reflection),
            # because ws_low is read-only (not writable), pull MUST overwrite ws_low
            # with the updated canonical version from main so auditor/consumer workspaces never keep stale copies!
            with open(main_low, "w", encoding="utf-8") as f:
                f.write("def foo(x: int) -> int: ...\n")

            pulled4 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled4, 1)
            with open(ws_low, "r", encoding="utf-8") as f:
                content_low_updated = f.read()
            self.assertIn("def foo(x: int) -> int: ...", content_low_updated)
            self.assertNotIn("# subagent comment", content_low_updated)

    def test_pull_propagates_upstream_change_when_unmodified_locally(self) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_scope = os.path.join(main_root, "scope")
            ws_scope = os.path.join(ws_dir, "scope")
            os.makedirs(os.path.join(main_scope, "low"), exist_ok=True)

            main_low = os.path.join(main_scope, "low", "unit.pyi")
            with open(main_low, "w", encoding="utf-8") as f:
                f.write("def foo() -> int: ...\n")

            pulled1 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled1, 1)

            # Upstream updates low spec
            with open(main_low, "w", encoding="utf-8") as f:
                f.write("def foo(x: int) -> int: ...\n")

            # Workspace has NOT modified ws_low
            pulled2 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled2, 1)

            ws_low = os.path.join(ws_scope, "low", "unit.pyi")
            with open(ws_low, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("def foo(x: int) -> int: ...", content)

    def test_pull_writable_target_handles_upstream_metadata_update_without_conflict(
        self,
    ) -> None:
        with (
            tempfile.TemporaryDirectory() as main_root,
            tempfile.TemporaryDirectory() as ws_dir,
        ):
            main_scope = os.path.join(main_root, "scope")
            ws_scope = os.path.join(ws_dir, "scope")
            os.makedirs(os.path.join(main_scope, "lib"), exist_ok=True)

            main_lib = os.path.join(main_scope, "lib", "unit.py")
            with open(main_lib, "w", encoding="utf-8") as f:
                f.write(
                    "def foo() -> int:\n    return 42\n\n"
                    "# --- AUTOFAB METADATA ---\n"
                    "# LAST_CLEANED: 2026-11-05T19:00:00Z\n"
                    "# CODE_HASH: 1234567890ab\n"
                    "# --- END AUTOFAB METADATA ---\n"
                )

            # First pull: initializes manifest and workspace
            pulled1 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled1, 1)

            # Upstream updates metadata only (e.g. QA audit stamp or cleaned timestamp)
            with open(main_lib, "w", encoding="utf-8") as f:
                f.write(
                    "def foo() -> int:\n    return 42\n\n"
                    "# --- AUTOFAB METADATA ---\n"
                    "# LAST_CLEANED: 2026-11-05T20:00:00Z\n"
                    "# QA_AUDIT: 2026-11-05T20:00:00Z\n"
                    "# --- END AUTOFAB METADATA ---\n"
                )

            # Pull again: must succeed without raising "Conflict detected during pull"
            pulled2 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled2, 1)

            ws_lib = os.path.join(ws_scope, "lib", "unit.py")
            with open(ws_lib, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("return 42", content)

            # Subagent makes local uncommitted code edits (modifying code while keeping existing CODE_HASH baseline)
            with open(ws_lib, "w", encoding="utf-8") as f:
                f.write(content.replace("return 42", "return 100"))

            # Upstream updates metadata again: must preserve subagent uncommitted edits without raising
            with open(main_lib, "w", encoding="utf-8") as f:
                f.write(
                    "def foo() -> int:\n    return 42\n\n"
                    "# --- AUTOFAB METADATA ---\n"
                    "# LAST_CLEANED: 2026-11-05T21:00:00Z\n"
                    "# QA_AUDIT: 2026-11-05T21:00:00Z\n"
                    "# --- END AUTOFAB METADATA ---\n"
                )

            pulled3 = self.synchronizer.pull(
                workspace_dir=ws_dir,
                main_root=main_root,
                role_name="lib",
                dir_scope="scope",
            )
            self.assertEqual(pulled3, 0)
            with open(ws_lib, "r", encoding="utf-8") as f:
                content3 = f.read()
            self.assertIn("return 100", content3)

            # Upstream updates actual code concurrently: must raise RuntimeError conflict
            with open(main_lib, "w", encoding="utf-8") as f:
                f.write(
                    "def foo() -> int:\n    return 999\n\n"
                    "# --- AUTOFAB METADATA ---\n"
                    "# --- END AUTOFAB METADATA ---\n"
                )

            with self.assertRaises(RuntimeError) as ctx:
                self.synchronizer.pull(
                    workspace_dir=ws_dir,
                    main_root=main_root,
                    role_name="lib",
                    dir_scope="scope",
                )
            self.assertIn("Conflict detected during pull", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-11-06T20:48:04Z
# LAST_CHANGED: 2026-11-06T20:48:04Z
# CHANGE: Test that pull overwrites read-only upstream files when canonical version changes in main
# COVERAGE_AUDIT: 2026-11-06T20:48:05Z
# QA_AUDIT: 2026-11-06T20:48:05Z
# --- END CLEANROOM METADATA ---

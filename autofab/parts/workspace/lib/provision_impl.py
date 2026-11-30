"""Low-level implementation for provision_impl."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
from typing import Any, List, Optional, Sequence, Set

from support.lib.lifecycle import auto_initialize, get_singleton, singleton

try:
    from support.lib import app_info, markdown_preprocessor
except Exception:
    import app_info  # type: ignore
    import markdown_preprocessor  # type: ignore
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.metadata.lib import src_metadata
from . import provision, role_registry, roles, scaffold, stub


def _classify_file_component_type(rel_path: str) -> str:
    """Classifies a file's component type from its basename."""
    stem = os.path.splitext(os.path.basename(rel_path))[0]
    for suffix in ("_pretense", "_test"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if stem.endswith("_ext"):
        return "external"
    if stem.endswith("_asm"):
        return "assembly"
    if stem.endswith("_impl"):
        return "implementation"
    return "interface"


def _compute_file_sha256(path: str) -> Optional[str]:
    """Computes SHA256 hex digest of a file, returning None if unreadable."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _save_pull_manifest(workspace_dir: str, manifest: dict[str, Any]) -> None:
    """Saves pull manifest tracking baseline file hashes."""
    manifest_path = os.path.join(workspace_dir, ".autofab", "pull_manifest.json")
    try:
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
    except OSError:
        pass


def _find_methodology_for_scope(root: str, dir_scope: str) -> Optional[str]:
    """Finds methodology binding from configuration files within dir_scope or upward."""
    if not dir_scope:
        return None
    scope_dir = os.path.join(root, dir_scope)
    root_abs = os.path.abspath(root)

    cfg_filenames = app_info.get_config_filenames()
    import tomllib

    for fname in cfg_filenames:
        cand = os.path.join(scope_dir, fname)
        if os.path.isfile(cand):
            try:
                with open(cand, "rb") as f:
                    data = tomllib.load(f)
                meth = data.get("methodology")
                if meth and isinstance(meth, str):
                    return meth.strip()
            except (OSError, tomllib.TOMLDecodeError):
                pass

    if os.path.isdir(scope_dir):
        try:
            for entry in os.listdir(scope_dir):
                sub = os.path.join(scope_dir, entry)
                if os.path.isdir(sub) and not entry.startswith((".", "bazel-", "venv")):
                    for fname in cfg_filenames:
                        sub_cand = os.path.join(sub, fname)
                        if os.path.isfile(sub_cand):
                            try:
                                with open(sub_cand, "rb") as f:
                                    data = tomllib.load(f)
                                meth = data.get("methodology")
                                if meth and isinstance(meth, str):
                                    return meth.strip()
                            except (OSError, tomllib.TOMLDecodeError):
                                pass
        except OSError:
            pass

    curr = os.path.abspath(scope_dir)
    while curr and curr.startswith(root_abs) and curr != root_abs:
        for fname in cfg_filenames:
            cand = os.path.join(curr, fname)
            if os.path.isfile(cand):
                try:
                    with open(cand, "rb") as f:
                        data = tomllib.load(f)
                    meth = data.get("methodology")
                    if meth and isinstance(meth, str):
                        return meth.strip()
                except (OSError, tomllib.TOMLDecodeError):
                    pass
        curr_parent = os.path.dirname(curr)
        if curr == curr_parent:
            break
        curr = curr_parent

    return None


def _resolve_active_methodology_pkg(
    resolved_root: str,
    dir_scope: str,
    role_def: Optional[roles.RoleDefinition] = None,
) -> Optional[str]:
    """Dynamically resolves the active methodology package directory name without hardcoding."""
    meth = _find_methodology_for_scope(resolved_root, dir_scope)
    if meth:
        clean = meth.lstrip("./").lstrip("/")
        if os.path.isdir(os.path.join(resolved_root, clean)):
            return clean

    if role_def:
        candidate_guides = [role_def.guide_path] if role_def.guide_path else []
        for ov in getattr(role_def, "component_overrides", {}).values():
            if ov.guide_path and ov.guide_path not in candidate_guides:
                candidate_guides.append(ov.guide_path)
        for gp in candidate_guides:
            for seg in gp.replace("\\", "/").split("/"):
                if (
                    seg
                    and seg != "guides"
                    and os.path.isdir(os.path.join(resolved_root, seg))
                ):
                    return seg
                if seg == "guides":
                    break

    if role_def and role_def.template:
        for seg in role_def.template.replace("\\", "/").split("/"):
            if (
                seg
                and seg != "templates"
                and os.path.isdir(os.path.join(resolved_root, seg))
            ):
                return seg
            if seg == "templates":
                break

    if dir_scope:
        top_scope = dir_scope.strip("/").split("/")[0]
        cand_pkg = os.path.join(resolved_root, top_scope)
        if os.path.isdir(cand_pkg) and (
            os.path.isdir(os.path.join(cand_pkg, "support"))
            or os.path.isdir(os.path.join(cand_pkg, "guides"))
            or os.path.isdir(os.path.join(cand_pkg, "templates"))
        ):
            return top_scope

    return None


def _project_for_role_workspace(
    content: str,
    filename: str,
    is_writable: bool,
    since_timestamp: Optional[str] = None,
) -> str:
    """Projects in-band metadata for role workspace: strips CHANGES: on writable targets, filters by timestamp on read-only."""
    return src_metadata.project_workspace_metadata(
        content,
        filename,
        strip_changes=is_writable,
        since_timestamp=since_timestamp,
    )


def _resolve_viewer_since_timestamp(
    src_f: str,
    rel: str,
    scope_dir: str,
    role_def: Any,
) -> Optional[str]:
    """Resolves viewer's LAST_CLEANED or <ROLE>_AUDIT timestamp for filtering read-only CHANGES:."""
    if role_def is None:
        return None
    audit_tag = getattr(role_def, "audit_tag", None)
    if audit_tag:
        meta = src_metadata.extract_metadata(src_f)
        return meta.audits.get(audit_tag) if meta else None
    src_pats = getattr(role_def, "src_patterns", None) or getattr(
        role_def, "writable_file_patterns", None
    )
    if not src_pats:
        return None
    parts = rel.replace("\\", "/").split("/")
    if "parts" not in parts:
        return None
    p_idx = parts.index("parts")
    if len(parts) <= p_idx + 2:
        return None
    unit_dir = "/".join(parts[: p_idx + 2])
    stem = os.path.splitext(parts[-1])[0]
    for sfx in ("_impl_test", "_pretense", "_test", "_impl", "_ext", "_asm"):
        if stem.endswith(sfx):
            stem = stem[: -len(sfx)]
            break
    timestamps: List[str] = []
    for pat in src_pats:
        if "{unit_dir}" not in pat and "{unit_name}" not in pat:
            continue
        cand_rel = pat.format(unit_dir=unit_dir, unit_name=stem)
        cand_abs = os.path.join(scope_dir, cand_rel)
        if os.path.isfile(cand_abs):
            t_meta = src_metadata.extract_metadata(cand_abs)
            if t_meta is None or not t_meta.last_cleaned:
                return None
            timestamps.append(t_meta.last_cleaned)
    return min(timestamps) if timestamps else None


def _copy_projected_file(
    src: str,
    dst: str,
    is_writable: bool,
    since_timestamp: Optional[str] = None,
) -> None:
    """Copies a file into a role workspace, projecting metadata headers."""
    try:
        with open(src, "r", encoding="utf-8") as f:
            content = f.read()
        projected = _project_for_role_workspace(
            content,
            os.path.basename(src),
            is_writable=is_writable,
            since_timestamp=since_timestamp,
        )
        _write_file_with_perms(dst, projected, readonly=not is_writable)
    except (UnicodeDecodeError, OSError):
        copy_file_with_perms(src, dst, readonly=not is_writable)


def _init_workspace_git_repo(workspace_dir: str) -> None:
    """Initializes an isolated local git tracking repository with committer identity and snapshot."""
    git_dir = os.path.join(workspace_dir, ".git")
    is_new = not os.path.exists(git_dir)
    try:
        if is_new:
            subprocess.run(
                ["git", "init"],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "config", "user.name", f"{app_info.APP_TITLE} Worker"],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "config", "user.email", f"worker@{app_info.APP_NAME}.local"],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
                text=True,
            )
            gitignore_path = os.path.join(workspace_dir, ".gitignore")
            if not os.path.exists(gitignore_path):
                state_dir_name = app_info.DEFAULT_STATE_DIR
                with open(gitignore_path, "w", encoding="utf-8") as f:
                    f.write(
                        "__pycache__/\n"
                        "*.py[cod]\n"
                        ".pytest_cache/\n"
                        "*.log\n"
                        f"{app_info.DEFAULT_PENDING_WORK_FILE}\n"
                        f"{app_info.DEFAULT_BLAME_BUFFER_FILE}\n"
                        f"{app_info.DEFAULT_AUDIT_BUFFER_FILE}\n"
                        f"{state_dir_name}/tasks/\n"
                        f"{state_dir_name}/artifacts/\n"
                    )
        subprocess.run(
            ["git", "add", "-A"],
            cwd=workspace_dir,
            check=True,
            capture_output=True,
            text=True,
        )
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=workspace_dir,
            check=True,
            capture_output=True,
            text=True,
        )
        if status_res.stdout.strip():
            msg = (
                "Initial workspace snapshot" if is_new else "Refresh workspace snapshot"
            )
            subprocess.run(
                ["git", "commit", "-m", msg],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
                text=True,
            )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        pass


BLAME_BUFFER_FILE = app_info.DEFAULT_BLAME_BUFFER_FILE
PENDING_WORK_FILE = app_info.DEFAULT_PENDING_WORK_FILE


def _is_runtime_support_library(fname: str) -> bool:
    """Returns True if file is a user-facing runtime API or type stub, excluding internal oracles."""
    base = fname.lower()
    if "lint" in base or "tool" in base or "runner" in base or "fuzz" in base:
        return False
    return fname.endswith((".py", ".pyi", ".bzl", ".toml"))


def _write_file_with_perms(
    path: str, content: str, readonly: bool = False, executable: bool = False
) -> None:
    """Writes a file with specific content and permissions."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    mode = 0o444 if readonly else 0o644
    if executable:
        mode |= 0o111
    try:
        os.chmod(path, mode)
    except OSError:
        pass


write_file_with_perms = _write_file_with_perms


def copy_file_with_perms(
    src: str, dst: str, readonly: bool = False, executable: bool = False
) -> None:
    """Copies a file and applies exact read-only or read-write permissions."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        try:
            os.chmod(dst, 0o644)
        except OSError:
            pass
    if src.endswith(".md"):
        try:
            with open(src, "r", encoding="utf-8") as fsrc:
                content = fsrc.read()
            processed = markdown_preprocessor.preprocess_markdown(content)
            with open(dst, "w", encoding="utf-8") as fdst:
                fdst.write(processed)
        except (UnicodeDecodeError, Exception):
            with open(src, "rb") as fsrc, open(dst, "wb") as fdst:
                while chunk := fsrc.read(1024 * 1024):
                    fdst.write(chunk)
    else:
        with open(src, "rb") as fsrc, open(dst, "wb") as fdst:
            while chunk := fsrc.read(1024 * 1024):
                fdst.write(chunk)
    shutil.copystat(src, dst)
    if executable:
        mode = 0o555 if readonly else 0o755
    else:
        mode = 0o444 if readonly else 0o644
    try:
        os.chmod(dst, mode)
    except OSError:
        pass


def _find_matching_files(root_dir: str, patterns: Sequence[str]) -> List[str]:
    """Finds relative file paths matching glob patterns within root_dir."""
    results: List[str] = []
    if not os.path.isdir(root_dir):
        return results
    for r, _, files in os.walk(root_dir):
        for f in files:
            full_path = os.path.join(r, f)
            rel_path = os.path.relpath(full_path, root_dir)
            if "support" in rel_path.split(os.sep)[:-1]:
                continue
            if any(
                fnmatch.fnmatch(rel_path, p)
                or fnmatch.fnmatch(rel_path, f"*/{p}")
                or fnmatch.fnmatch(rel_path, f"*{p}")
                or fnmatch.fnmatch(f, p)
                for p in patterns
            ):
                results.append(rel_path)
    return results


def unlock_workspace_directories(workspace_dir: str) -> None:
    """Restores write permissions (0o755) on all directories within a workspace."""
    if not os.path.isdir(workspace_dir):
        return
    try:
        os.chmod(workspace_dir, 0o755)
    except OSError:
        pass
    for dirpath, dirs, _ in os.walk(workspace_dir, followlinks=False):
        for d in dirs:
            dp = os.path.join(dirpath, d)
            if not os.path.islink(dp):
                try:
                    os.chmod(dp, 0o755)
                except OSError:
                    pass


def _classify_workspace_directories(
    workspace_dir: str,
    role_def: Optional[role_registry.RoleDefinition] = None,
    dir_scope: str = "",
) -> Set[str]:
    """Returns the set of directory paths that must remain writable (0o755)."""
    ws_abs = os.path.realpath(workspace_dir)
    writable_dirs: Set[str] = {ws_abs, os.path.join(ws_abs, "bin")}

    writable_patterns = list(role_def.writable_file_patterns) if role_def else []
    if not writable_patterns:
        return writable_dirs

    for dirpath, _, files in os.walk(ws_abs, followlinks=False):
        rel_dir = os.path.relpath(dirpath, ws_abs)
        if rel_dir == ".":
            rel_dir = ""
        path_parts = rel_dir.split(os.sep) if rel_dir else []
        # Exclude support, guides, and bin from ever being classified as writable target dirs
        if "support" in path_parts or "guides" in path_parts or "bin" in path_parts:
            continue

        for f in files:
            rel_f = os.path.join(rel_dir, f) if rel_dir else f
            rel_norm = rel_f.replace(os.sep, "/")
            fname = os.path.basename(rel_norm)
            if any(
                fnmatch.fnmatch(rel_norm, p)
                or fnmatch.fnmatch(rel_norm, f"*/{p}")
                or fnmatch.fnmatch(rel_norm, f"*{p}")
                or fnmatch.fnmatch(fname, p)
                for p in writable_patterns
            ):
                cur = os.path.abspath(dirpath)
                while cur.startswith(ws_abs):
                    writable_dirs.add(cur)
                    if cur == ws_abs:
                        break
                    cur = os.path.dirname(cur)
                break

        for pat in writable_patterns:
            pat_norm = pat.replace("\\", "/")
            pat_dir = os.path.dirname(pat_norm).lstrip("*").lstrip("/")
            if pat_dir and rel_dir.replace(os.sep, "/").endswith(pat_dir):
                cur = os.path.abspath(dirpath)
                while cur.startswith(ws_abs):
                    writable_dirs.add(cur)
                    if cur == ws_abs:
                        break
                    cur = os.path.dirname(cur)

    return writable_dirs


def lock_workspace_directories(
    workspace_dir: str,
    role_def: Optional[role_registry.RoleDefinition] = None,
    dir_scope: str = "",
    role_name: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> None:
    """Locks non-writable directories in a workspace to 0o555 while preserving 0o755 on target directories."""
    if not os.path.isdir(workspace_dir):
        return
    resolved_role_def = role_def
    if resolved_role_def is None and role_name:
        try:
            reg = get_singleton(role_registry.WorkspaceRegistry)
            resolved_role_def = reg.resolve_role_definition(
                role_name, repo_root=repo_root, dir_scope=dir_scope
            )
        except Exception:
            resolved_role_def = None

    writable_dirs = _classify_workspace_directories(
        workspace_dir, role_def=resolved_role_def, dir_scope=dir_scope
    )

    # First unlock everything so we can traverse cleanly
    unlock_workspace_directories(workspace_dir)

    for dirpath, dirs, _ in os.walk(workspace_dir, topdown=False, followlinks=False):
        d_abs = os.path.realpath(dirpath)
        if d_abs not in writable_dirs:
            try:
                os.chmod(d_abs, 0o555)
            except OSError:
                pass


@singleton
class WorkspaceProvisioner(provision.WorkspaceProvisioner):
    """Realizes role workspace directory provisioning, permissions, and runner deployment."""


    def __init__(self) -> None:
        pass

    # Contract: MUST restore write permissions (0o755) on all directories in a role workspace.
    def unlock_workspace_directories(self, workspace_dir: str) -> None:
        unlock_workspace_directories(workspace_dir)

    # Contract: MUST lock non-writable directories in a role workspace to 0o555 while preserving 0o755 on declared target directories.
    def lock_workspace_directories(
        self,
        workspace_dir: str,
        role_name: Optional[str] = None,
        dir_scope: str = "",
        repo_root: Optional[str] = None,
    ) -> None:
        lock_workspace_directories(
            workspace_dir,
            role_name=role_name,
            dir_scope=dir_scope,
            repo_root=repo_root,
        )

    # Contract: Copies a file and applies exact read-only, writable, or executable permissions.
    def copy_file_with_permissions(
        self,
        src: str,
        dst: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        copy_file_with_perms(src, dst, readonly=readonly, executable=executable)

    # Contract: Writes text content to a destination file and applies exact permissions.
    def write_file_with_permissions(
        self,
        dst: str,
        content: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        scaffolder = get_singleton(scaffold.WorkspaceScaffolder)
        scaffolder.write_file_with_permissions(
            dst, content, readonly=readonly, executable=executable
        )

    # Contract: Packages executable runner tools into the specified bin directory.
    def deploy_runner_zipapps(self, bin_dir: str) -> None:
        scaffolder = get_singleton(scaffold.WorkspaceScaffolder)
        scaffolder.deploy_runner_zipapps(bin_dir)

    # Contract: Synthesizes role-tailored AGENTS.md instructions in the workspace root.
    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> None:
        registry = get_singleton(role_registry.WorkspaceRegistry)
        root = registry.discover_repository_root(repo_root)
        role_def = registry.resolve_role_definition(
            role_name, root, dir_scope=dir_scope
        )
        scaffolder = get_singleton(scaffold.WorkspaceScaffolder)
        scaffolder.write_role_agents_guide(workspace_dir, role_def, dir_scope)

    # Contract: Synchronizes read-only test stubs for stub role dependencies.
    def sync_test_stubs(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
    ) -> int:
        registry = get_singleton(role_registry.WorkspaceRegistry)
        root = registry.discover_repository_root(repo_root)
        role_def = registry.resolve_role_definition(
            role_name, root, dir_scope=dir_scope
        )
        stub_synth = get_singleton(stub.WorkspaceStubSynthesizer)
        return stub_synth.sync_all_stub_deps(
            workspace_dir=workspace_dir,
            main_root=root,
            role_def=role_def,
            dir_scope=dir_scope,
        )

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
        registry = get_singleton(role_registry.WorkspaceRegistry)
        resolved_root = registry.discover_repository_root(repo_root)
        role_def = registry.resolve_role_definition(
            role_name, resolved_root, dir_scope=dir_scope
        )
        workspace_dir = registry.compute_workspace_dir(
            role_name,
            dir_scope,
            resolved_root,
            custom_dest,
            component_type=component_type,
        )

        if os.path.isdir(workspace_dir):
            unlock_workspace_directories(workspace_dir)

        if reset and os.path.isdir(workspace_dir):
            stale_candidates = set(app_info.get_pending_work_filenames()) | set(
                app_info.get_blame_buffer_filenames()
            )
            for stale_f in sorted(stale_candidates):
                sp = os.path.join(workspace_dir, stale_f)
                if os.path.isfile(sp):
                    try:
                        os.remove(sp)
                    except OSError:
                        pass
            try:
                for fname in os.listdir(workspace_dir):
                    if fname.startswith((f".{app_info.APP_NAME}_", ".dsh_prompt_")):
                        fp = os.path.join(workspace_dir, fname)
                        if os.path.isfile(fp):
                            os.remove(fp)
            except OSError:
                pass
            state_dir = app_info.resolve_state_dir(workspace_dir, create=False)
            if os.path.isdir(state_dir):
                dsh_sess = os.path.join(state_dir, "dsh_session_id.txt")
                if os.path.isfile(dsh_sess):
                    try:
                        os.remove(dsh_sess)
                    except OSError:
                        pass

        os.makedirs(workspace_dir, exist_ok=True)
        bin_dir = os.path.join(workspace_dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)

        scaffolder = get_singleton(scaffold.WorkspaceScaffolder)

        ws_scope = dir_scope.strip("/").split("/")[-1] if dir_scope else ""
        scope_dir = os.path.join(resolved_root, dir_scope)
        if os.path.isdir(scope_dir):
            for dirpath, _, filenames in os.walk(scope_dir):
                rel_d = os.path.relpath(dirpath, scope_dir)
                ws_d = (
                    os.path.join(workspace_dir, ws_scope, rel_d)
                    if rel_d != "."
                    else os.path.join(workspace_dir, ws_scope)
                )
                os.makedirs(ws_d, exist_ok=True)
                if "__init__.py" in filenames:
                    src_init = os.path.join(dirpath, "__init__.py")
                    dst_init = os.path.join(ws_d, "__init__.py")
                    if not os.path.isfile(dst_init):
                        _copy_projected_file(src_init, dst_init, is_writable=False)
                for cfg_file in app_info.get_config_filenames():
                    if cfg_file in filenames:
                        src_cfg = os.path.join(dirpath, cfg_file)
                        dst_cfg = os.path.join(ws_d, cfg_file)
                        if not os.path.isfile(dst_cfg):
                            copy_file_with_perms(src_cfg, dst_cfg, readonly=True)
            stub_synth = get_singleton(stub.WorkspaceStubSynthesizer)
            writable_rel = _find_matching_files(
                scope_dir, role_def.writable_file_patterns
            )
            readonly_rel = _find_matching_files(
                scope_dir, role_def.readonly_file_patterns
            )
            if component_type == "interface":
                writable_rel = [
                    r
                    for r in writable_rel
                    if _classify_file_component_type(r)
                    not in ("implementation", "external")
                ]
                readonly_rel = [
                    r
                    for r in readonly_rel
                    if _classify_file_component_type(r)
                    not in ("implementation", "external")
                ]
            elif component_type == "implementation":
                demoted = [
                    r
                    for r in writable_rel
                    if _classify_file_component_type(r) != "implementation"
                ]
                writable_rel = [
                    r
                    for r in writable_rel
                    if _classify_file_component_type(r) == "implementation"
                ]
                seen_ro = set(readonly_rel)
                for r in demoted:
                    if r not in seen_ro:
                        readonly_rel.append(r)
                        seen_ro.add(r)

            for rel in writable_rel:
                if stub_synth.is_stub_dep_file(rel, role_def, resolved_root):
                    continue
                src_f = os.path.join(scope_dir, rel)
                dst_f = os.path.join(workspace_dir, ws_scope, rel)
                _copy_projected_file(src_f, dst_f, is_writable=True)

            for rel in readonly_rel:
                if stub_synth.is_stub_dep_file(rel, role_def, resolved_root):
                    continue
                src_f = os.path.join(scope_dir, rel)
                dst_f = os.path.join(workspace_dir, ws_scope, rel)
                since_ts = _resolve_viewer_since_timestamp(
                    src_f, rel, scope_dir, role_def
                )
                _copy_projected_file(
                    src_f, dst_f, is_writable=False, since_timestamp=since_ts
                )

            initial_manifest: dict[str, dict[str, str]] = {}
            for rel in writable_rel:
                src_f = os.path.join(scope_dir, rel)
                dst_f = os.path.join(workspace_dir, ws_scope, rel)
                if os.path.isfile(src_f) and os.path.isfile(dst_f):
                    s_h = _compute_file_sha256(src_f)
                    w_h = _compute_file_sha256(dst_f)
                    c_h = src_metadata.compute_file_code_hash(dst_f)
                    if s_h and w_h:
                        entry = {"main_hash": s_h, "ws_hash": w_h}
                        if c_h:
                            entry["code_hash"] = c_h
                        initial_manifest[rel] = entry
            for rel in readonly_rel:
                src_f = os.path.join(scope_dir, rel)
                dst_f = os.path.join(workspace_dir, ws_scope, rel)
                if os.path.isfile(src_f) and os.path.isfile(dst_f):
                    s_h = _compute_file_sha256(src_f)
                    w_h = _compute_file_sha256(dst_f)
                    c_h = src_metadata.compute_file_code_hash(dst_f)
                    if s_h and w_h:
                        entry = {"main_hash": s_h, "ws_hash": w_h}
                        if c_h:
                            entry["code_hash"] = c_h
                        initial_manifest[rel] = entry
            if initial_manifest:
                _save_pull_manifest(workspace_dir, initial_manifest)

            if role_def.stub_role_deps:
                stub_synth.sync_all_stub_deps(
                    workspace_dir=workspace_dir,
                    main_root=resolved_root,
                    role_def=role_def,
                    dir_scope=dir_scope,
                )

            if role_def.fused_roles:
                for c_role in role_def.fused_roles:
                    try:
                        c_def = registry.resolve_role_definition(
                            c_role, resolved_root, dir_scope=dir_scope
                        )
                        scaffolder.create_missing_target_skeletons(
                            workspace_dir=workspace_dir,
                            repo_root=resolved_root,
                            dir_scope=dir_scope,
                            role_def=c_def,
                            component_type=component_type,
                        )
                    except Exception:
                        pass
            else:
                scaffolder.create_missing_target_skeletons(
                    workspace_dir=workspace_dir,
                    repo_root=resolved_root,
                    dir_scope=dir_scope,
                    role_def=role_def,
                    component_type=component_type,
                )

        active_pkg = _resolve_active_methodology_pkg(resolved_root, dir_scope, role_def)

        guides_to_copy: List[str] = []
        if role_def.guide_path:
            guides_to_copy.append(role_def.guide_path)
        for ov in getattr(role_def, "component_overrides", {}).values():
            if ov.guide_path and ov.guide_path not in guides_to_copy:
                guides_to_copy.append(ov.guide_path)
        if role_def.fused_roles:
            for c_role in role_def.fused_roles:
                try:
                    c_def = registry.resolve_role_definition(
                        c_role, resolved_root, dir_scope=dir_scope
                    )
                    if c_def.guide_path and c_def.guide_path not in guides_to_copy:
                        guides_to_copy.append(c_def.guide_path)
                    for ov in getattr(c_def, "component_overrides", {}).values():
                        if ov.guide_path and ov.guide_path not in guides_to_copy:
                            guides_to_copy.append(ov.guide_path)
                except Exception:
                    pass

        is_fused_ws = bool(role_def.fused_roles)
        try:
            from autofab.support.lib import experiments as _exp_mod, markdown_preprocessor as _md_prep
        except ImportError:
            from support.lib import experiments as _exp_mod, markdown_preprocessor as _md_prep  # type: ignore

        guide_flags = set(_exp_mod.get_active_experiments())
        if is_fused_ws:
            guide_flags.add("fused")

        for g_path in guides_to_copy:
            guide_candidates = [
                os.path.join(resolved_root, g_path),
            ]
            if active_pkg:
                guide_candidates.append(os.path.join(resolved_root, active_pkg, g_path))
                guide_candidates.append(
                    os.path.join(
                        resolved_root, active_pkg, "guides", os.path.basename(g_path)
                    )
                )
            guide_src = next((c for c in guide_candidates if os.path.isfile(c)), None)
            if guide_src:
                root_guide_dst = os.path.join(
                    workspace_dir, "guides", os.path.basename(g_path)
                )
                with open(guide_src, "r", encoding="utf-8") as gf:
                    raw_guide = gf.read()
                if "<!--" in raw_guide and "if" in raw_guide.lower():
                    rendered_guide = _md_prep.preprocess_markdown(
                        raw_guide,
                        active_experiments=guide_flags,
                        filename=guide_src,
                    )
                    os.makedirs(os.path.dirname(root_guide_dst), exist_ok=True)
                    if os.path.exists(root_guide_dst):
                        try:
                            os.chmod(root_guide_dst, 0o644)
                        except OSError:
                            pass
                    with open(root_guide_dst, "w", encoding="utf-8") as df:
                        df.write(rendered_guide)
                    try:
                        os.chmod(root_guide_dst, 0o444)
                    except OSError:
                        pass
                else:
                    copy_file_with_perms(guide_src, root_guide_dst, readonly=True)

        for cfg_name in (
            "pyproject.toml",
            "model_configs.toml",
            "uv.lock",
            ".python-version",
            *app_info.get_config_filenames(),
        ):
            cfg_src = os.path.join(resolved_root, cfg_name)
            if os.path.isfile(cfg_src):
                cfg_dst = os.path.join(workspace_dir, cfg_name)
                copy_file_with_perms(cfg_src, cfg_dst, readonly=False)

        ws_pyproject = os.path.join(workspace_dir, "pyproject.toml")
        if os.path.isfile(ws_pyproject):
            try:
                with open(ws_pyproject, "r", encoding="utf-8") as f:
                    ptext = f.read()
                # Contract: MUST strip readme declaration attributes from provisioned pyproject.toml to prevent build backend failures.
                ptext = re.sub(r"(?m)^\s*readme\s*=.*$\n?", "", ptext)
                # Contract: MUST configure type-checking to cover the workspace without directory exclusions.
                ptext = re.sub(
                    r"\[tool\.pyright\][^\[]*include\s*=\s*\[[^\]]*\]",
                    '[tool.pyright]\ninclude = ["."]',
                    ptext,
                    flags=re.DOTALL,
                )
                clean_scope = dir_scope.strip("/").split("/")[0] if dir_scope else ""
                if clean_scope:
                    ptext = ptext.replace(f'"{clean_scope}",', "").replace(
                        f'"{clean_scope}"', ""
                    )
                if dir_scope:
                    ptext = ptext.replace(f'"{dir_scope}",', "").replace(
                        f'"{dir_scope}"', ""
                    )
                if ws_scope and ws_scope != clean_scope:
                    ptext = ptext.replace(f'"{ws_scope}",', "").replace(
                        f'"{ws_scope}"', ""
                    )
                ptext = re.sub(
                    r"testpaths\s*=\s*\[[^\]]*\]",
                    'testpaths = ["."]',
                    ptext,
                )
                pypaths_cfg = ['"."']
                if ws_scope:
                    pypaths_cfg.append(f'"{ws_scope}"')
                    pypaths_cfg.append(f'"{ws_scope}/parts"')
                pypaths_str = f"pythonpath = [{', '.join(pypaths_cfg)}]"
                if "pythonpath" in ptext:
                    ptext = re.sub(
                        r"pythonpath\s*=\s*\[[^\]]*\]",
                        pypaths_str,
                        ptext,
                    )
                elif "[tool.pytest.ini_options]" in ptext:
                    ptext = ptext.replace(
                        "[tool.pytest.ini_options]",
                        f"[tool.pytest.ini_options]\n{pypaths_str}",
                    )
                with open(ws_pyproject, "w", encoding="utf-8") as f:
                    f.write(ptext)
                try:
                    os.chmod(ws_pyproject, 0o444)
                except OSError:
                    pass
            except OSError:
                pass

        target_pkgs = [active_pkg] if active_pkg else []

        for entry in target_pkgs:
            pkg_dir = os.path.join(resolved_root, entry)
            if not os.path.isdir(pkg_dir):
                continue
            s_lib = os.path.join(pkg_dir, "support", "lib")
            if os.path.isdir(s_lib):
                d_support = os.path.join(workspace_dir, "support")
                d_lib = os.path.join(d_support, "lib")
                os.makedirs(d_lib, exist_ok=True)
                s_init = os.path.join(pkg_dir, "support", "__init__.py")
                if os.path.isfile(s_init):
                    copy_file_with_perms(
                        s_init, os.path.join(d_support, "__init__.py"), readonly=True
                    )
                lib_init = os.path.join(s_lib, "__init__.py")
                if os.path.isfile(lib_init):
                    copy_file_with_perms(
                        lib_init, os.path.join(d_lib, "__init__.py"), readonly=True
                    )
                import py_compile

                for fname in os.listdir(s_lib):
                    sf = os.path.join(s_lib, fname)
                    if not os.path.isfile(sf):
                        continue
                    if _is_runtime_support_library(fname):
                        if fname.endswith(".py") and not fname.endswith("__init__.py"):
                            base_name = fname[:-3]
                            pyc_dest = os.path.join(d_lib, f"{base_name}.pyc")
                            try:
                                py_compile.compile(
                                    sf, pyc_dest, optimize=2, doraise=True
                                )
                                os.chmod(pyc_dest, 0o444)
                            except Exception:
                                pass
                            stub_src = os.path.join(s_lib, f"{base_name}.pyi")
                            if os.path.isfile(stub_src):
                                copy_file_with_perms(
                                    stub_src,
                                    os.path.join(d_lib, f"{base_name}.pyi"),
                                    readonly=True,
                                )
                            stale_py = os.path.join(d_lib, fname)
                            if os.path.isfile(stale_py):
                                try:
                                    os.chmod(stale_py, 0o644)
                                    os.remove(stale_py)
                                except OSError:
                                    pass
                        else:
                            df = os.path.join(d_lib, fname)
                            copy_file_with_perms(sf, df, readonly=True)

                is_pretense_role = bool(
                    getattr(role_def, "pipeline", None) == "pretense"
                    or any(
                        "pretense" in str(p)
                        for p in getattr(role_def, "output_patterns", ())
                    )
                    or any(
                        "pretense" in str(p)
                        for p in getattr(role_def, "readonly_file_patterns", ())
                    )
                    or "pretense" in str(getattr(role_def, "role_name", "")).lower()
                )
                if is_pretense_role:
                    pretense_pyi_src = os.path.join(
                        resolved_root, "pretense", "parts", "pretense", "low", "pretense.pyi"
                    )
                    if not os.path.isfile(pretense_pyi_src):
                        try:
                            import pretense as _pretense_mod

                            pretense_pyi_src = os.path.join(
                                os.path.dirname(os.path.abspath(_pretense_mod.__file__)),
                                "parts",
                                "pretense",
                                "low",
                                "pretense.pyi",
                            )
                        except ImportError:
                            pretense_pyi_src = ""
                    if pretense_pyi_src and os.path.isfile(pretense_pyi_src):
                        copy_file_with_perms(
                            pretense_pyi_src,
                            os.path.join(d_lib, "pretense.pyi"),
                            readonly=True,
                        )

        scaffolder.deploy_runner_zipapps(bin_dir, role_def=role_def)

        cross_tests_script = os.path.join(resolved_root, "bin", "run_cross_tests.py")
        if os.path.isfile(cross_tests_script):
            copy_file_with_perms(
                cross_tests_script,
                os.path.join(bin_dir, "run_cross_tests.py"),
                readonly=True,
            )

        resolved_batch_size: Optional[int] = None
        resolved_max_feedback_chars: Optional[int] = None
        resolved_model_name: Optional[str] = model
        if model:
            m_cfg_file = os.path.join(resolved_root, "model_configs.toml")
            if os.path.isfile(m_cfg_file):
                try:
                    import tomllib

                    with open(m_cfg_file, "rb") as mf:
                        m_data = tomllib.load(mf)
                    models_sec = m_data.get("models", {})
                    clean_model = model.strip()
                    for prefix in ("dsh ", "antigravity ", "models."):
                        if clean_model.startswith(prefix):
                            clean_model = clean_model[len(prefix) :].strip()
                    target_cfg = None
                    if clean_model in models_sec:
                        target_cfg = models_sec[clean_model]
                    else:
                        for k, v in models_sec.items():
                            if isinstance(v, dict) and (
                                v.get("model") == clean_model or k == clean_model
                            ):
                                target_cfg = v
                                break
                    if target_cfg:
                        resolved_batch_size = target_cfg.get(
                            "subagent_batch_size"
                        ) or target_cfg.get("batch_size")
                        resolved_max_feedback_chars = target_cfg.get(
                            "max_feedback_chars"
                        )
                        resolved_model_name = clean_model
                except Exception:
                    pass

        scaffolder.write_role_metadata(
            workspace_dir,
            role_def.role_name,
            ws_scope,
            resolved_root,
            model=resolved_model_name,
            batch_size=resolved_batch_size,
            max_feedback_chars=resolved_max_feedback_chars,
            fused_roles=role_def.fused_roles or None,
            common_spec_roles=role_def.common_spec_roles or None,
            main_dir_scope=dir_scope,
            component_type=component_type,
        )
        scaffolder.write_role_agents_guide(workspace_dir, role_def, ws_scope)
        is_auditor = not bool(role_def.writable_file_patterns) or bool(
            role_def.audit_tag
        )
        if not is_auditor:
            _init_workspace_git_repo(workspace_dir)
        else:
            git_dir = os.path.join(workspace_dir, ".git")
            if os.path.exists(git_dir):
                shutil.rmtree(git_dir, ignore_errors=True)

        descriptor = role_registry.WorkspaceDescriptor(
            workspace_dir=workspace_dir,
            main_repository_root=resolved_root,
            directory_scope=dir_scope,
            role_definition=role_def,
            component_type=component_type,
        )
        registry.record_workspace(descriptor, resolved_root)
        return descriptor


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T05:28:00Z
# LAST_CHANGED: 2026-11-11T14:00:00Z
# CHANGE: Add dynamic workspace directory locking and unlocking across role rounds
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__

"""Low-level implementation for check_impl."""

from __future__ import annotations

import ast
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from support.lib.lifecycle import LifecycleResolutionError, auto_initialize, get_default_registry, get_singleton, singleton
from autofab.parts.agent.lib import node_config, session as agent_session
from autofab.parts.control.lib import submit
from autofab.parts.metadata.lib import src_metadata
from autofab.parts.workspace.lib import (
    provision,
    role_registry,
    sync,
)

try:
    from support.lib import app_info
except ImportError:
    import app_info  # type: ignore
from . import (
    check,
    pending,
    work,
)


def _normalize_unit_stem(name: str) -> str:
    norm = name.strip().lstrip("/").replace("\\", "/")
    stem = os.path.splitext(os.path.basename(norm))[0]
    changed = True
    while changed:
        changed = False
        for suffix in ("_pretense", "_test"):
            if stem.endswith(suffix):
                stem = stem[: -len(suffix)]
                changed = True
                break
    return stem


def is_auditor_role(role_name: str, repo_root: Optional[str] = None) -> bool:
    if not role_name:
        return False
    clean_r = role_name.split(":")[-1].strip().lower()
    reg = get_singleton(role_registry.WorkspaceRegistry)
    try:
        r_def = reg.resolve_role_definition(clean_r, repo_root=repo_root)
        if r_def.fused_roles:
            return False
        return bool(r_def.audit_tag or not r_def.src_pattern)
    except Exception:
        return False


def resolve_common_spec_files(
    role_name: str,
    part_dir: str,
    unit_name: Optional[str],
    ws_root: str,
    repo_root: Optional[str] = None,
) -> List[str]:
    """Resolves existing specification files for a unit from the active role's common_spec_roles."""
    if not unit_name:
        return []
    clean_r = role_name.split(":")[-1].strip().lower()
    norm_pd = part_dir.replace("\\", "/")
    dir_scope = (
        norm_pd.split("/parts/", 1)[0].strip("/") or None
        if "/parts/" in norm_pd
        else None
    )
    reg = get_singleton(role_registry.WorkspaceRegistry)
    try:
        r_def = reg.resolve_role_definition(
            clean_r, repo_root=repo_root, dir_scope=dir_scope
        )
    except Exception:
        return []

    meta = get_current_role_metadata()
    spec_roles = list(
        getattr(r_def, "common_spec_roles", None)
        or (meta.get("common_spec_roles") if meta else None)
        or r_def.star_role_deps
        or []
    )
    if not spec_roles:
        return []

    resolved: List[str] = []
    base_unit = unit_name[:-5] if unit_name.endswith("_impl") else unit_name

    for s_role in spec_roles:
        try:
            s_def = reg.resolve_role_definition(s_role, repo_root=repo_root)
        except Exception:
            continue
        if not s_def.src_pattern:
            continue

        cands = [s_def.src_pattern.format(unit_dir=part_dir, unit_name=unit_name)]
        if base_unit != unit_name:
            cands.append(
                s_def.src_pattern.format(unit_dir=part_dir, unit_name=base_unit)
            )

        found_any = False
        for c in cands:
            full_ws = os.path.join(ws_root, c) if not os.path.isabs(c) else c
            full_repo = (
                os.path.join(repo_root, c)
                if (repo_root and not os.path.isabs(c))
                else None
            )

            if os.path.isfile(full_ws):
                rel = os.path.relpath(full_ws, ws_root)
                if rel not in resolved:
                    resolved.append(rel)
                found_any = True
            elif full_repo and os.path.isfile(full_repo):
                rel = os.path.relpath(full_repo, repo_root) if repo_root else c
                if rel not in resolved:
                    resolved.append(rel)
                found_any = True

        if not found_any and cands:
            if cands[0] not in resolved:
                resolved.append(cands[0])

    return resolved


def resolve_feedback_targets(
    role_name: str,
    part_dir: str,
    unit_name: Optional[str],
    ws_root: str,
    repo_root: Optional[str] = None,
) -> List[str]:
    """Resolves existing candidate feedback target files for blame routing."""
    if not unit_name:
        return []
    clean_r = role_name.split(":")[-1].strip().lower()
    norm_pd = part_dir.replace("\\", "/")
    dir_scope = (
        norm_pd.split("/parts/", 1)[0].strip("/") or None
        if "/parts/" in norm_pd
        else None
    )
    reg = get_singleton(role_registry.WorkspaceRegistry)
    try:
        r_def = reg.resolve_role_definition(
            clean_r, repo_root=repo_root, dir_scope=dir_scope
        )
    except Exception:
        return []

    fb_deps = list(r_def.feedback_role_deps or ()) + list(
        getattr(r_def, "star_feedback_role_deps", ()) or ()
    )
    if not fb_deps:
        return []

    resolved: List[str] = []
    base_unit = unit_name[:-5] if unit_name.endswith("_impl") else unit_name

    for fb_role in fb_deps:
        fb_clean = fb_role.split(":")[-1].strip().lower()
        try:
            fb_def = reg.resolve_role_definition(
                fb_clean, repo_root=repo_root, dir_scope=dir_scope
            )
        except Exception:
            continue
        pats: List[str] = []
        if fb_def.src_pattern:
            pats.append(fb_def.src_pattern)
        for p in getattr(fb_def, "src_patterns", ()) or ():
            if p and p not in pats:
                pats.append(p)
        for cr in getattr(fb_def, "fused_roles", ()) or ():
            try:
                cr_def = reg.resolve_role_definition(
                    cr, repo_root=repo_root, dir_scope=dir_scope
                )
                if cr_def.src_pattern and cr_def.src_pattern not in pats:
                    pats.append(cr_def.src_pattern)
                for p in getattr(cr_def, "src_patterns", ()) or ():
                    if p and p not in pats:
                        pats.append(p)
            except Exception:
                pass
        if not pats:
            continue

        cands: List[str] = []
        for pat in pats:
            c1 = pat.format(unit_dir=part_dir, unit_name=unit_name)
            if c1 not in cands:
                cands.append(c1)
            if base_unit != unit_name:
                c2 = pat.format(unit_dir=part_dir, unit_name=base_unit)
                if c2 not in cands:
                    cands.append(c2)

        found_any = False
        for c in cands:
            full_ws = os.path.join(ws_root, c) if not os.path.isabs(c) else c
            full_repo = (
                os.path.join(repo_root, c)
                if (repo_root and not os.path.isabs(c))
                else None
            )

            path_to_record = None
            if os.path.isfile(full_ws):
                path_to_record = os.path.relpath(full_ws, ws_root)
            elif full_repo and os.path.isfile(full_repo):
                path_to_record = (
                    os.path.relpath(full_repo, repo_root) if repo_root else c
                )

            if path_to_record:
                if path_to_record not in resolved:
                    resolved.append(path_to_record)
                found_any = True

        if not found_any and cands:
            cand_rel = cands[0]
            if cand_rel not in resolved:
                resolved.append(cand_rel)

    return resolved


def _is_test_file(target: str) -> bool:
    norm = target.replace("\\", "/").lower()
    return (
        "/tests/" in norm
        or norm.startswith("tests/")
        or norm.endswith(("_test.py", "_test.pyi", "_pretense.py"))
    )


def _is_role_writable_file(role_def: Any, file_path: str) -> bool:
    if not role_def:
        return True
    patterns = (
        role_def.writable_file_patterns
        if hasattr(role_def, "writable_file_patterns")
        else None
    ) or ()
    if not patterns:
        return False
    import fnmatch

    norm_path = file_path.replace("\\", "/")
    fname = os.path.basename(norm_path)
    for pat in patterns:
        pat_norm = pat.replace("\\", "/")
        file_pat = pat_norm.split("/")[-1] if "/" in pat_norm else pat_norm
        dir_part = pat_norm.split("/")[0] if "/" in pat_norm else ""
        if fnmatch.fnmatch(norm_path, f"*{pat_norm}") or fnmatch.fnmatch(
            norm_path, pat_norm
        ):
            return True
        if fnmatch.fnmatch(fname, pat_norm) or fnmatch.fnmatch(fname, file_pat):
            if (
                not dir_part
                or f"/{dir_part}/" in norm_path
                or norm_path.startswith(f"{dir_part}/")
                or norm_path == fname
            ):
                return True
        if pat_norm.endswith("/*") and pat_norm[:-2] in norm_path:
            return True
        if "/*." in pat_norm:
            if f"/{dir_part}/" in norm_path or norm_path.startswith(f"{dir_part}/"):
                return True
    return False


def _is_target_owned_by_role(
    target: str,
    ws_root: str,
    main_root: str,
    meta: Optional[Dict[str, Any]],
    role_name: str,
    dir_scope: str = "",
) -> bool:
    clean_r = role_name.split(":")[-1].strip().lower() if role_name else ""
    if not clean_r:
        return True

    # Auditor role check
    if is_auditor_role(clean_r, repo_root=main_root):
        if _is_test_file(target):
            return False
        sub_coord = get_singleton(submit.SubmissionCoordinator)
        target_path, _ = sub_coord.resolve_submit_target(
            target, ws_root, clean_r, dir_scope
        )
        if not target_path or not os.path.isfile(target_path):
            target_path, _ = sub_coord.resolve_submit_target(
                target, main_root, clean_r, dir_scope
            )
        return bool(target_path and os.path.isfile(target_path))

    # Producer / author role check
    reg = get_singleton(role_registry.WorkspaceRegistry)
    try:
        role_def = reg.resolve_role_definition(clean_r, repo_root=main_root)
    except Exception:
        role_def = None

    sub_coord = get_singleton(submit.SubmissionCoordinator)
    target_path, _ = sub_coord.resolve_submit_target(
        target, ws_root, clean_r, dir_scope
    )
    if not target_path or not os.path.isfile(target_path):
        target_path, _ = sub_coord.resolve_submit_target(
            target, main_root, clean_r, dir_scope
        )

    cand = target_path or target

    # 1. Enforce read-only check: if file is in workspace and is read-only, producer does NOT own it
    if target_path and target_path.startswith(ws_root) and os.path.isfile(target_path):
        try:
            st = os.stat(target_path)
            if not bool(st.st_mode & stat.S_IWUSR):
                return False
        except OSError:
            return False

    # 2. Check writable file patterns
    if role_def:
        if not _is_role_writable_file(role_def, cand) and not _is_role_writable_file(
            role_def, target
        ):
            return False

    return True


def _verify_and_revert_readonly_integrity(
    ws_root: str, main_root: str, role_name: str, dir_scope: str = ""
) -> Optional[str]:
    """Verifies that package __init__.py files have not been modified.

    If any unauthorized modification is detected, reverts the file from canonical state,
    restores read-only permissions, and returns an error description.
    """
    if (
        not ws_root
        or not main_root
        or os.path.realpath(ws_root) == os.path.realpath(main_root)
    ):
        return None

    tampered_files: List[str] = []
    ws_scope = dir_scope.strip("/").split("/")[-1] if dir_scope else ""
    scan_root = ws_root
    if dir_scope and os.path.isdir(os.path.join(ws_root, dir_scope)):
        scan_root = os.path.join(ws_root, dir_scope)
    elif ws_scope and os.path.isdir(os.path.join(ws_root, ws_scope)):
        scan_root = os.path.join(ws_root, ws_scope)

    for root, dirs, files in os.walk(scan_root):
        dirs[:] = [
            d
            for d in dirs
            if d
            not in (
                "support",
                ".git",
                ".venv",
                "__pycache__",
                ".antigravity",
                "bin",
                ".bazel",
                "staging_tests",
                "guides",
            )
        ]
        if "__init__.py" in files:
            init_ws = os.path.join(root, "__init__.py")
            rel_p = os.path.relpath(init_ws, ws_root)
            rel_norm = rel_p.replace("\\", "/")
            main_rel = rel_norm
            if dir_scope and ws_scope and dir_scope != ws_scope:
                if rel_norm.startswith(ws_scope + "/"):
                    main_rel = dir_scope.strip("/") + "/" + rel_norm[len(ws_scope) + 1 :]
            main_init = os.path.join(main_root, main_rel)
            if not os.path.isfile(main_init) and dir_scope:
                cand = os.path.join(main_root, dir_scope.strip("/"), rel_norm)
                if os.path.isfile(cand):
                    main_init = cand
            if os.path.isfile(main_init):
                try:
                    with open(init_ws, "rb") as f_ws, open(main_init, "rb") as f_main:
                        if f_ws.read() != f_main.read():
                            shutil.copy2(main_init, init_ws)
                            try:
                                os.chmod(init_ws, 0o444)
                            except OSError:
                                pass
                            tampered_files.append(rel_p)
                except OSError:
                    pass
            else:
                try:
                    with open(init_ws, "r", encoding="utf-8", errors="replace") as f_ws:
                        if f_ws.read().strip():
                            with open(init_ws, "w", encoding="utf-8") as f_ws_w:
                                f_ws_w.write("")
                            try:
                                os.chmod(init_ws, 0o444)
                            except OSError:
                                pass
                            tampered_files.append(rel_p)
                except OSError:
                    pass

    if tampered_files:
        unique_tampered = list(dict.fromkeys(tampered_files))
        return (
            f"Package __init__.py file(s) have been modified: "
            f"{', '.join(unique_tampered)}. "
            f"Workers are strictly prohibited from modifying package __init__.py. "
            f"Reverted to canonical repository state."
        )
    return None


def record_check_executed(ws_root: str, target_path: str, passed: bool) -> None:
    """Records file verification execution and content hash in state directory (.last_check_files.json)."""
    state_dir = app_info.resolve_state_dir(ws_root)
    rec_file = os.path.join(state_dir, ".last_check_files.json")
    records: Dict[str, Any] = {}
    if os.path.isfile(rec_file):
        try:
            with open(rec_file, "r", encoding="utf-8") as f:
                records = json.load(f)
        except (OSError, json.JSONDecodeError):
            records = {}
    norm_path = os.path.realpath(target_path)
    mtime = os.path.getmtime(target_path) if os.path.isfile(target_path) else 0.0
    import hashlib

    content_hash = ""
    if os.path.isfile(target_path):
        try:
            with open(target_path, "rb") as f:
                content_hash = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            content_hash = ""
    rec = {
        "mtime": mtime,
        "content_hash": content_hash,
        "passed": passed,
    }
    records[norm_path] = rec
    try:
        rel_path = os.path.relpath(norm_path, ws_root)
        records[rel_path] = rec
    except ValueError:
        pass
    try:
        with open(rec_file, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
    except OSError:
        pass


def _is_checked_since_modification(ws_root: str, target_path: str) -> bool:
    """Returns True if the target has been checked via check_files since its last modification."""
    rec_file = os.path.join(
        app_info.resolve_state_dir(ws_root), ".last_check_files.json"
    )
    if not os.path.isfile(rec_file):
        return False
    try:
        with open(rec_file, "r", encoding="utf-8") as f:
            records = json.load(f)
    except (OSError, json.JSONDecodeError):
        return False
    norm_path = os.path.realpath(target_path)
    rel_path = ""
    try:
        rel_path = os.path.relpath(norm_path, ws_root)
    except ValueError:
        pass
    rec = records.get(norm_path) or (records.get(rel_path) if rel_path else None)
    if not rec:
        return False
    if not os.path.isfile(target_path):
        return True
    import hashlib

    try:
        with open(target_path, "rb") as f:
            cur_hash = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return False
    rec_hash = rec.get("content_hash", "")
    if rec_hash:
        return bool(cur_hash == rec_hash)
    cur_mtime = os.path.getmtime(target_path)
    return bool(cur_mtime <= rec.get("mtime", 0.0))


def _extract_unacted_feedback(file_path: str) -> List[str]:
    """Extracts unacted feedback lines from a target file's metadata header."""
    if not file_path or not os.path.isfile(file_path):
        return []
    feedback_items: List[str] = []
    try:
        try:
            from autofab.parts.metadata.lib import src_metadata  # type: ignore
        except ImportError:
            import src_metadata  # type: ignore
        meta = src_metadata.extract_metadata(file_path)
        if meta and meta.feedback:
            for item in meta.feedback:
                clean_item = re.sub(r"^\[.*?\]:\s*", "", item.strip())
                if clean_item and clean_item not in feedback_items:
                    feedback_items.append(clean_item)
            return feedback_items
    except Exception:
        pass
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            in_header = False
            in_feedback = False
            for line in f:
                stripped = line.strip()
                if "CLEANROOM METADATA" in stripped or "AUTOFAB METADATA" in stripped:
                    in_header = True
                    continue
                if (
                    "END CLEANROOM METADATA" in stripped
                    or "END AUTOFAB METADATA" in stripped
                    or (in_header and stripped == "-->")
                ):
                    break
                if not in_header:
                    continue
                if stripped.startswith("#"):
                    stripped = stripped.lstrip("#").strip()
                if stripped.startswith("FEEDBACK:"):
                    in_feedback = True
                    continue
                if in_feedback:
                    if stripped.startswith("-"):
                        item = stripped.lstrip("-").strip()
                        clean_item = re.sub(r"^\[.*?\]:\s*", "", item)
                        if clean_item and clean_item not in feedback_items:
                            feedback_items.append(clean_item)
                    elif stripped and not stripped.startswith("-"):
                        in_feedback = False
    except OSError:
        pass
    return feedback_items


def _symbols_for_line_spans(file_path: str, line_spec: str) -> List[str]:
    """Resolves enclosing Python function/class symbol names overlapping line_spec."""
    if not file_path.endswith((".py", ".pyi")) or not line_spec:
        return []
    spans: List[Tuple[int, int]] = []
    for tok in line_spec.split(","):
        tok = tok.strip()
        if not tok or tok in ("NEW", "superseded"):
            continue
        if tok.startswith("del@"):
            try:
                ln = int(tok[4:])
                spans.append((ln, ln))
            except ValueError:
                pass
            continue
        if "-" in tok:
            p0, p1 = tok.split("-", 1)
            try:
                spans.append((int(p0), int(p1)))
            except ValueError:
                pass
        else:
            try:
                ln = int(tok)
                spans.append((ln, ln))
            except ValueError:
                pass
    if not spans:
        return []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except Exception:
        return []
    found: List[str] = []

    def _visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                s_ln = getattr(child, "lineno", 0)
                e_ln = getattr(child, "end_lineno", s_ln) or s_ln
                qname = f"{prefix}.{child.name}" if prefix else child.name
                if isinstance(child, ast.ClassDef):
                    before = len(found)
                    _visit(child, qname)
                    if len(found) == before and any(
                        not (b < s_ln or a > e_ln) for a, b in spans
                    ):
                        if qname not in found:
                            found.append(qname)
                else:
                    if any(not (b < s_ln or a > e_ln) for a, b in spans):
                        if qname not in found:
                            found.append(qname)

    _visit(tree)
    return found


def _extract_scoped_changes(
    file_path: str, audit_tag: Optional[str] = None
) -> List[str]:
    """Extracts formatted CHANGES: entries from a workspace-projected file's metadata, optionally filtered since audit_tag."""
    if not file_path or not os.path.isfile(file_path):
        return []
    try:
        try:
            from autofab.parts.metadata.lib import src_metadata  # type: ignore
        except ImportError:
            import src_metadata  # type: ignore
        meta = src_metadata.extract_metadata(file_path)
        if meta and meta.changes:
            changes = list(meta.changes)
            if audit_tag and hasattr(meta, "audits") and meta.audits:
                last_audit_ts = meta.audits.get(audit_tag)
                if last_audit_ts:
                    changes = [
                        ce
                        for ce in changes
                        if getattr(ce, "timestamp", "") > last_audit_ts
                    ]
            if changes:
                out: List[str] = []
                for ce in changes:
                    line_str = src_metadata.format_change_entry_line(ce)
                    syms = _symbols_for_line_spans(
                        file_path, getattr(ce, "lines", "") or ""
                    )
                    if syms:
                        line_str += f" [Symbols: {', '.join(syms)}]"
                    out.append(line_str)
                return out
            return []
        if meta and meta.change_summary:
            return [meta.change_summary]
    except Exception:
        pass
    return []


def _extract_last_change_comment(file_path: str) -> Optional[str]:
    """Extracts the latest # CHANGE: comment from the file metadata header or file comments."""
    if not file_path or not os.path.isfile(file_path):
        return None
    try:
        try:
            from autofab.parts.metadata.lib import src_metadata  # type: ignore
        except ImportError:
            import src_metadata  # type: ignore
        meta = src_metadata.extract_metadata(file_path)
        if meta and meta.change_summary:
            return meta.change_summary
    except Exception:
        pass
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                stripped = line.strip()
                if "CHANGE:" in stripped:
                    m = re.search(r"CHANGE:\s*(.*)", stripped)
                    if m:
                        change_text = m.group(1).strip()
                        if change_text.endswith("-->"):
                            change_text = change_text[:-3].strip()
                        if change_text:
                            return change_text
    except OSError:
        pass
    return None


def _extract_primary_failure(
    stdout: str,
    stderr: str,
    is_timeout: bool = False,
    timeout_sec: Optional[float] = None,
) -> str:
    """Extracts the primary failure exception, assertion, or error diagnostic from command output."""
    if is_timeout:
        return f"Execution timed out after {timeout_sec or 0:.1f}s (possible infinite loop or deadlock detected in code under test)."
    combined = (stdout + "\n" + stderr).strip()
    if not combined:
        return "Verification failed with non-zero exit status."

    lines = combined.splitlines()
    failed_lines = [
        line.strip() for line in lines if line.strip().startswith("FAILED ")
    ]
    scoped_e_lines: List[str] = []
    if not failed_lines:
        for idx, raw_line in enumerate(lines):
            m_ut = re.match(r"^===\s+(\S+)\s+\([^)]+\)\s+===$", raw_line.strip())
            if m_ut:
                failed_lines.append(f"FAILED {m_ut.group(1)}")
                for sub_line in lines[idx + 1 :]:
                    st = sub_line.strip()
                    if re.match(r"^===\s+\S+\s+\([^)]+\)\s+===$", st) or st.startswith(
                        "--- Failure Details:"
                    ):
                        break
                    if re.match(r"^E\s+([A-Za-z_]+Error:|assert )", st) or re.match(
                        r"^[A-Za-z_]+Error:", st
                    ):
                        scoped_e_lines.append(st)
                        break
                break
    e_lines = scoped_e_lines or [
        line.strip()
        for line in lines
        if re.match(r"^E\s+([A-Za-z_]+Error:|assert )", line.strip())
        or re.match(r"^[A-Za-z_]+Error:", line.strip())
    ]
    if failed_lines:
        if e_lines:
            return f"{failed_lines[0]} ({e_lines[0]})"
        return failed_lines[0]
    if e_lines:
        return e_lines[0]

    explicit_fail_lines = [
        line.strip()
        for line in combined.splitlines()
        if line.strip().startswith(("[FAIL]", "FAIL:", "Error:"))
    ]
    if explicit_fail_lines:
        return explicit_fail_lines[0]

    err_lines = [
        line.strip()
        for line in combined.splitlines()
        if (
            "error:" in line.lower()
            or (
                "fail" in line.lower()
                and not re.search(r"\b0\s+failed\b", line.lower())
            )
        )
    ]
    if err_lines:
        return err_lines[0]

    non_empty = [line.strip() for line in combined.splitlines() if line.strip()]
    return non_empty[-1] if non_empty else "Verification failed."


def _strip_arbiter_reminders(text: str, ws_root: str = "") -> str:
    """Strips redundant arbiter reminder banners and scrubs workspace-root prefixes."""
    if not text:
        return text
    patterns = [
        r"(?:\n|^)(?:={40,}\n)?\[(?:QA|PRETENSE QA|COVERAGE) ARBITER REMINDER[^\]]*\].*?(?:={40,}|\Z)",
        r"(?:\n|^)AGENT GUIDANCE / COVERAGE ARBITER REMINDER.*?(?:={40,}|\Z)",
    ]
    cleaned = text
    for pat in patterns:
        cleaned = re.sub(pat, "", cleaned, flags=re.DOTALL)
    if ws_root:
        cleaned = _scrub_workspace_paths(cleaned, ws_root)
    return cleaned.strip()


def _scrub_workspace_paths(text: str, ws_root: str) -> str:
    """Rewrites absolute role-workspace path prefixes to workspace-relative paths."""
    if not text or not ws_root:
        return text
    raw_root = ws_root.rstrip("/\\")
    real_root = os.path.realpath(ws_root).rstrip("/\\")
    candidates = {raw_root, real_root}
    for r in (raw_root, real_root):
        if r.startswith("/private/var/") or r.startswith("/private/tmp/"):
            candidates.add(r[len("/private") :])
    cleaned = text
    for root in sorted((c for c in candidates if c), key=len, reverse=True):
        cleaned = cleaned.replace(root + "/", "").replace(root + "\\", "")
        cleaned = re.sub(rf"{re.escape(root)}(?![\w./\\-])", ".", cleaned)
    return cleaned


def _dedupe_dirty_reasons(reasons: Sequence[str], ws_root: str) -> List[str]:
    """Deduplicates dirty reasons (normalizing paths) and drops generic 'not been cleaned' when actionable reasons exist."""
    seen: set[str] = set()
    cleaned: List[str] = []
    for r in reasons:
        norm = _scrub_workspace_paths(r, ws_root) if ws_root else r
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    actionable = [r for r in cleaned if "has not been cleaned" not in r]
    return actionable if actionable else cleaned


def _print_triage_summary(
    ws_root: str,
    target_path: str,
    active_unit: Optional[str],
    part_dir: str,
    role_name: str,
    stdout: str,
    stderr: str,
    is_timeout: bool = False,
    timeout_sec: Optional[float] = None,
    main_root: Optional[str] = None,
) -> None:
    """Prints the structured triage summary and specification grounding reminders."""
    target_rel = _scrub_workspace_paths(target_path, ws_root) if ws_root else target_path
    audit_tag: Optional[str] = None
    try:
        norm_pd = part_dir.replace("\\", "/")
        dir_scope = (
            norm_pd.split("/parts/", 1)[0].strip("/") or None
            if "/parts/" in norm_pd
            else None
        )
        reg = get_singleton(role_registry.WorkspaceRegistry)
        r_def = reg.resolve_role_definition(
            role_name, repo_root=main_root, dir_scope=dir_scope
        )
        audit_tag = getattr(r_def, "audit_tag", None) or None
    except Exception:
        pass
    scoped_changes = _extract_scoped_changes(target_path, audit_tag=audit_tag)
    change_header = _extract_last_change_comment(target_path) or "(None recorded)"
    primary_failure = _extract_primary_failure(
        stdout, stderr, is_timeout=is_timeout, timeout_sec=timeout_sec
    )
    candidate_culprit = target_rel

    spec_files = resolve_common_spec_files(
        role_name, part_dir, active_unit, ws_root, repo_root=main_root
    )
    spec_desc = ", ".join(spec_files) if spec_files else "the common specification"
    fb_targets = resolve_feedback_targets(
        role_name, part_dir, active_unit, ws_root, repo_root=main_root
    )
    if target_rel and target_rel not in fb_targets:
        fb_targets = [target_rel] + fb_targets

    print("\n" + "=" * 80)
    print(
        f"======================= {app_info.get_app_title()} Triage Summary ======================="
    )
    print(f"Target: {target_rel}")
    if scoped_changes:
        print("Author's Changes Since Last Audit:")
        for ch_line in scoped_changes:
            print(f"  - {ch_line}")
    else:
        print(f'Author\'s Latest # CHANGE: "{change_header}"')
    for fb_rel in fb_targets:
        if fb_rel == target_rel:
            continue
        fb_abs = (
            os.path.join(ws_root, fb_rel)
            if ws_root and not os.path.isabs(fb_rel)
            else fb_rel
        )
        fb_changes = _extract_scoped_changes(fb_abs, audit_tag=audit_tag)
        if fb_changes:
            print(f"Candidate Changes Since Last Audit ({fb_rel}):")
            for ch_line in fb_changes:
                print(f"  - {ch_line}")
    print(f"Primary Failure: {primary_failure}")
    fb_list = ", ".join(fb_targets) if fb_targets else candidate_culprit
    print(f"Candidate Culprit Files: {fb_list}")
    print("\nACTION REQUIRED:")
    print("• You are an AUDITOR, not an author. Do NOT write debug scripts.")
    print(f"• Audit the failure against the specification ({spec_desc}).")
    print('• Stage blame attribution via: bin/blame <culprit_file> "<critique>"')
    print("• Commit blame and conclude the target via: bin/submit <target>")
    print(
        "• After submitting, if more targets remain in your batch, run 'bin/get_work'; once 'bin/submit' emits the round conclusion directive, stop immediately."
    )
    print("=" * 80)

    print("\n" + "-" * 80)
    print(
        "BLAME ROUTING (DETERMINE CULPRIT FROM SPECIFICATION & FEEDBACK TARGET SOURCE CODE):"
    )
    print(f"• Ground Truth Specification: {spec_desc}")
    print("• Candidate Files That Can Receive Feedback:")
    for fb_path in fb_targets:
        print(f"  - {fb_path}")
    print("• Routing Rules:")
    print(
        "  1. Look at the specification contracts and the source code of the candidate feedback files above."
    )
    print(
        "  2. Determine which of those files you should blame for each observed problem against the specification."
    )
    print(
        f"  3. TARGET DISPARITY WARNING: The target you checked is '{target_rel}', but verification involves multiple files. NEVER default to blaming '{target_rel}' simply because it was the file you called bin/check_files on! Look at the specification and the source code of all candidate feedback files above to determine which file actually contains the defect."
    )
    print("-" * 80)

    if "coverage" in role_name:
        print(
            "\n[COVERAGE ARBITER REMINDER - EXPLAIN FEEDBACK IN TERMS OF SPECIFICATION]\n"
            f"• Blame feedback MUST be provided in terms of how the file being blamed is not compliant with the common source of truth specification ({spec_desc}).\n"
            "• Line numbers MAY be mentioned ONLY IF they reference the file being blamed.\n"
            "• DO NOT expose details (line numbers, code snippets, or internal symbols) of other files.\n"
            "• Translate uncovered statements and branches into missing specification requirements or scenario cases.\n"
            "• If an uncovered branch is an unreachable defensive check or caller assumption guaranteed by the specification, instruct the implementation author to prune it or mark it as unreachable according to the methodology.\n"
            "• If an uncovered line persists after tests were updated or across multiple rounds, examine the library implementation closely: trace control flow and invariants to verify whether the line is structurally unreachable or defensive dead code; if unreachable, blame the library (prune, with unreachable:, or unreachable())."
        )
    elif "pretense" in role_name:
        print(
            "\n[PRETENSE QA ARBITER REMINDER - RULES ON ERRORS AND PRECONDITIONS]\n"
            f"• Blame feedback MUST be provided in terms of how the blamed file violates the specification ({spec_desc}).\n"
            "• Line numbers MAY be mentioned ONLY IF they reference the file being blamed.\n"
            "• DO NOT expose details (line numbers, code snippets, or internal symbols) of other files.\n"
            "• Frame test failures strictly as contract discrepancies against the specification.\n"
            "• An unhandled *Error or test failure can indicate:\n"
            "  - An implementation module is defective (raised an unexpected error, violated postconditions, or misused collaborators).\n"
            "  - A verification or test module is defective (missing preconditions in require(), invalid transition logic, or invalid assertions).\n"
            "  - An imported dependency or synthesized fake is modeled incorrectly.\n"
            "• Precondition guards in require(...) MUST ONLY check self.state (rule PN009), NEVER target (SUT).\n"
            '• Single-paragraph blame: exactly 2 arguments (bin/blame <culprit_file> "<critique>"), no newlines.'
        )
    else:
        print(
            "\n[QA ARBITER REMINDER - EXPLAIN DEFECTS IN TERMS OF SPECIFICATION]\n"
            f"• Blame feedback MUST be provided in terms of how the file being blamed is not compliant with the common source of truth specification ({spec_desc}).\n"
            "• Line numbers MAY be mentioned ONLY IF they reference the file being blamed.\n"
            "• DO NOT expose details (line numbers, code snippets, or internal symbols) of other files.\n"
            "• Frame test failures strictly as contract discrepancies against the specification.\n"
            "• Explain the expected postcondition outcome versus the observed behavior.\n"
            "• Checked preconditions raising contracted errors (*Error) MUST be tested via assertRaises to verify the error is raised. However, tests must never assert graceful returns on precondition violations, and cannot assert state after an error because system state after an exception is undefined. Preconditions without errors define undefined behavior and are untestable."
        )
    if "LifecycleResolutionError" in stdout or "LifecycleResolutionError" in stderr:
        print(
            "\n[COLLABORATOR LIFECYCLE ROUTING NOTE]\n"
            "• Library modules (lib/*.py) MUST resolve collaborator protocols via get_singleton(Protocol) and MUST NEVER import sibling *_impl modules directly.\n"
            "• LifecycleResolutionError for an external collaborator protocol belongs to pretense/*_impl_pretense.py (missing make_sut() / Test*Real / @fake registration) or tests/*_test.py, NOT lib/*.py."
        )
    print("=" * 80 + "\n")


def find_workspace_root() -> str:
    """Discovers root of commissioned role workspace or repo root."""
    curr = os.getcwd()
    while curr and curr != os.path.dirname(curr):
        if any(
            os.path.isfile(os.path.join(curr, d))
            for d in app_info.get_role_descriptors()
        ):
            return curr
        curr = os.path.dirname(curr)
    return os.getcwd()


def get_current_role_metadata() -> Optional[Dict[str, Any]]:
    """Loads role descriptor from current workspace if present."""
    ws_root = find_workspace_root()
    for d in app_info.get_role_descriptors():
        p = os.path.join(ws_root, d)
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return None
    return None


def _resolve_main_root(
    ws_root: str, meta: Optional[Dict[str, Any]], repo_root: Optional[str] = None
) -> str:
    if repo_root:
        return os.path.realpath(repo_root)
    try:
        reg = get_singleton(role_registry.WorkspaceRegistry)
        return os.path.realpath(reg.discover_repository_root(ws_root))
    except (KeyError, LifecycleResolutionError):
        if meta and meta.get("main_repository_root"):
            return os.path.realpath(meta["main_repository_root"])
        env_main = app_info.get_main_root()
        if env_main and os.path.isdir(env_main):
            return os.path.realpath(env_main)
        curr = os.path.abspath(ws_root or os.getcwd())
        check_role = curr
        while check_role and check_role != os.path.dirname(check_role):
            if any(
                os.path.isfile(os.path.join(check_role, d))
                for d in app_info.get_role_descriptors()
            ):
                parent_dir = os.path.dirname(check_role)
                if (
                    os.path.basename(parent_dir)
                    in app_info.get_role_workspaces_containers()
                ):
                    return os.path.realpath(os.path.dirname(parent_dir))
                return os.path.realpath(parent_dir)
            check_role = os.path.dirname(check_role)
        return os.path.realpath(curr)


def _compute_role_work_queue(
    role_name: str,
    dir_scope: str,
    repo_root: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Computes ready and blocked dirty work items for a role."""
    mgr = get_singleton(work.WorkspaceWorkManager)
    ready_items, blocked_items = mgr.compute_role_work_queue(
        role_name, dir_scope, repo_root
    )

    def _to_dict(it: Any) -> Dict[str, Any]:
        if isinstance(it, dict):
            return it
        stem = os.path.splitext(os.path.basename(it.target_file))[0]
        if stem.endswith("_test"):
            stem = stem[:-5]
        elif stem.endswith("_pretense"):
            stem = stem[:-9]
        dirtiness_reasons = (
            it.dirtiness_reasons
            if hasattr(it, "dirtiness_reasons")
            else (it.reasons if hasattr(it, "reasons") else ())
        )
        dependency_files = (
            it.dependency_files
            if hasattr(it, "dependency_files")
            else (it.dependencies if hasattr(it, "dependencies") else ())
        )
        contract_files = it.contract_files if hasattr(it, "contract_files") else ()
        return {
            "unit_name": stem,
            "role": it.role_name,
            "target_file": it.target_file,
            "reasons": list(dirtiness_reasons or ()),
            "contract_files": list(contract_files or ()),
            "dependencies": list(dependency_files or ()),
        }

    return [_to_dict(it) for it in ready_items], [_to_dict(it) for it in blocked_items]


def _find_agent_node_config_module() -> Any:
    for k, m in list(sys.modules.items()):
        if (
            k in ("node_config", "agent_node_config")
            or k.endswith(".node_config")
            or k.endswith(".agent_node_config")
        ):
            if hasattr(m, "NodeConfig"):
                return m
    try:
        import importlib

        try:
            return importlib.import_module("autofab.parts.agent.lib.node_config")
        except ImportError:
            return importlib.import_module("node_config")
    except ImportError:
        pass
    return None


def _ensure_cli_node_config(main_root: Optional[str] = None) -> None:
    node_cfg_cls = node_config.NodeConfig
    cfg = None
    if node_cfg_cls is not None:
        try:
            cfg = get_singleton(node_cfg_cls)
        except (KeyError, LifecycleResolutionError):
            cfg = None

    reg = get_default_registry()
    ws_reg = get_singleton(role_registry.WorkspaceRegistry)
    ws_root = find_workspace_root()
    meta = get_current_role_metadata()
    resolved_main = _resolve_main_root(ws_root, meta, repo_root=main_root)
    roles = ws_reg.list_roles(repo_root=resolved_main)
    role_defs = {r.role_name: r for r in roles}

    if cfg is None:

        class CliNodeConfig:
            tier = agent_session.agent_session

            def __init__(self, r_defs: Dict[str, Any]) -> None:
                self.role_definitions = r_defs
                self.read_only_files = set()
                self.read_write_files = set()
                self.allows_step_mode = False
                self.is_step_mode = False
                self.guide_file = None
                self.templates = {}
                self.template_parameters = {}
                self.guide = None
                self.blame_targets_by_node = {}
                self.verification_checks = ()
                self.verification_checks_by_node = {}
                self.src_file_alias_by_node = {}
                self.verification_success_message = None
                self.feedback = ()
                self.per_node_info_by_node = {}

        cli_cfg = CliNodeConfig(role_defs)
        keys: List[Any] = [CliNodeConfig, node_config.NodeConfig]
        reg.register_instance(
            cli_cfg,
            keys=keys,
            tier=agent_session.agent_session,
        )
    else:
        cfg_any: Any = cfg
        if not hasattr(cfg_any, "role_definitions") or not cfg_any.role_definitions:
            setattr(cfg_any, "role_definitions", role_defs)


def _resolve_active_model_entry(
    meta: Optional[Dict[str, Any]],
    ws_root: str,
    main_root: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Resolves active model configuration entry from model_configs.toml."""
    search_roots = [main_root, ws_root] if main_root else [ws_root]
    for s_root in search_roots:
        if not s_root:
            continue
        model_cfg_path = os.path.join(s_root, "model_configs.toml")
        if os.path.isfile(model_cfg_path):
            try:
                import tomllib

                with open(model_cfg_path, "rb") as mf:
                    m_data = tomllib.load(mf)
                target_model = (meta.get("model") if meta else None) or m_data.get(
                    "default"
                )
                if (
                    target_model
                    and "models" in m_data
                    and target_model in m_data["models"]
                ):
                    return m_data["models"][target_model]
            except Exception:
                pass
    return None


def _resolve_effective_max_failures(
    meta: Optional[Dict[str, Any]],
    ws_root: str,
    main_root: Optional[str] = None,
) -> int:
    """Resolves effective max test failures threshold, defaulting to 5 for local engines and 100 for non-local."""
    if meta and meta.get("max_failures") is not None:
        try:
            return int(meta["max_failures"])
        except (ValueError, TypeError):
            pass

    m_entry = _resolve_active_model_entry(meta, ws_root, main_root)
    if m_entry is not None:
        mf_val = m_entry.get("max_failures")
        if mf_val is not None:
            try:
                return int(mf_val)
            except (ValueError, TypeError):
                pass
        tier_val = m_entry.get("tier")
        prov = str(m_entry.get("provider", "")).lower()
        base_url = str(m_entry.get("base_url", "")).lower()
        is_local = (
            tier_val == 1
            or prov == "mlx"
            or "8000" in base_url
            or "localhost" in base_url
        )
        return 5 if is_local else 100

    tier_val = meta.get("tier") if meta else None
    is_local = tier_val == 1
    return 5 if is_local else 100


def _classify_unit_type(unit_name: str) -> str:
    if unit_name.endswith("_ext"):
        return "external"
    if unit_name.endswith("_asm"):
        return "assembly"
    if unit_name.endswith("_impl"):
        return "implementation"
    return "interface"


def _target_component_type(target_file: str) -> str:
    stem = os.path.splitext(os.path.basename(target_file))[0]
    for sfx in ("_pretense", "_test"):
        if stem.endswith(sfx):
            stem = stem[: -len(sfx)]
            break
    return _classify_unit_type(stem) if stem else ""


def _resolve_workspace_guide_path(
    ws_root: str, guide_path: Optional[str]
) -> Optional[str]:
    """Resolves a role definition guide path to its workspace-relative path ('guides/<basename>')."""
    if not guide_path:
        return None
    ws_guide = f"guides/{os.path.basename(guide_path)}"
    if os.path.isfile(os.path.join(ws_root, ws_guide)):
        return ws_guide
    if os.path.isfile(os.path.join(ws_root, guide_path)):
        return guide_path
    return ws_guide


_INHERIT_ANTIGRAVITY_MODELS: Tuple[Tuple[str, str], ...] = (
    ("argon", "Gemini Argon"),
    ("carbon", "Gemini Carbon"),
)


def _verify_antigravity_inherit_model(
    ws_root: str, meta: Optional[Dict[str, Any]]
) -> Optional[str]:
    """Verifies when an inherit-only Gemini model (argon/carbon) is configured on antigravity that the active subagent is using it."""
    if not meta:
        return None
    cfg_model = str(meta.get("model") or "").strip().lower()
    expected_match: Optional[Tuple[str, str]] = None
    for token, display_name in _INHERIT_ANTIGRAVITY_MODELS:
        if token in cfg_model:
            expected_match = (token, display_name)
            break
    if expected_match is None:
        return None
    expected_token, expected_display = expected_match
    harness = str(meta.get("harness") or "antigravity").strip().lower()
    if harness not in ("antigravity", ""):
        return None

    ag_dir = os.environ.get("ANTIGRAVITY_BRAIN_DIR") or os.path.expanduser(
        "~/.gemini/antigravity"
    )
    brain_dir = os.path.join(ag_dir, "brain")
    conv_dir = os.path.join(ag_dir, "conversations")
    if not os.path.isdir(brain_dir) or not os.path.isdir(conv_dir):
        return None

    ws_name = os.path.basename(ws_root)
    candidate_cids: List[Tuple[float, str]] = []
    try:
        for entry in os.listdir(brain_dir):
            if entry.startswith("."):
                continue
            t_file = os.path.join(
                brain_dir, entry, ".system_generated", "logs", "transcript.jsonl"
            )
            if not os.path.isfile(t_file):
                continue
            try:
                mtime = os.path.getmtime(t_file)
                with open(t_file, "r", encoding="utf-8", errors="replace") as f:
                    head = "".join(f.readline() for _ in range(4))
                if ws_root in head or ws_name in head:
                    candidate_cids.append((mtime, entry))
            except OSError:
                continue
    except OSError:
        return None

    if not candidate_cids:
        return None

    candidate_cids.sort(key=lambda x: x[0], reverse=True)
    cid = candidate_cids[0][1]
    db_path = os.path.join(conv_dir, f"{cid}.db")
    if not os.path.isfile(db_path):
        return None

    try:
        import sqlite3

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            cur = conn.cursor()
            cur.execute("SELECT data FROM gen_metadata ORDER BY idx DESC LIMIT 3")
            rows = cur.fetchall()
        finally:
            conn.close()
        for (blob,) in rows:
            if not isinstance(blob, (bytes, bytearray)):
                continue
            text = blob.decode("utf-8", errors="ignore").lower()
            if expected_token in text:
                return None
            m = re.search(r"(gemini-[a-z0-9\.\-]+|claude-[a-z0-9\.\-]+)", text)
            if m:
                actual_model = m.group(1)
                return (
                    f"Error: Model '{meta.get('model')}' was specified (which requires 'inherit' in Antigravity), "
                    f"but the active conversation is executing on '{actual_model}' instead of {expected_display}.\n"
                    f"Please manually switch your model in Antigravity to '{expected_display}' before requesting the run again."
                )
    except Exception:
        return None
    return None


# Contract: Realizes work discovery and file verification for role workspaces in agent_session tier.
@singleton
class WorkspaceChecker(check.WorkspaceChecker):
    """Executes work discovery and file verification for role workspaces."""


    # Contract: Evaluates dirty work in local workspace and prints ready tasks, synchronizing from main repository and respecting batch_size and max_feedback_chars.
    def run_get_work(
        self,
        dir_scope: Optional[str] = None,
        repo_root: Optional[str] = None,
        force: bool = False,
        batch_size: Optional[int] = None,
    ) -> int:
        ws_root = os.path.realpath(find_workspace_root())
        meta = get_current_role_metadata()
        inherit_err = _verify_antigravity_inherit_model(ws_root, meta)
        if inherit_err:
            print(f"\n[CRITICAL MODEL MISMATCH] {inherit_err}", file=sys.stderr)
            print(f"\n[CRITICAL MODEL MISMATCH] {inherit_err}")
            return 1
        role_name = (
            str((meta.get("role_name") or meta.get("role") or "") if meta else "")
            .split(":")[-1]
            .strip()
            .lower()
        )
        d_scope = dir_scope or (
            (meta.get("dir_scope") or meta.get("parts_dir", "")) if meta else ""
        )
        if not d_scope:
            try:
                for entry in os.listdir(ws_root):
                    if os.path.isdir(
                        os.path.join(ws_root, entry, "parts")
                    ) and not entry.startswith((".", "bazel-", "venv")):
                        d_scope = entry
                        break
            except OSError:
                pass

        main_root = _resolve_main_root(ws_root, meta, repo_root)
        _ensure_cli_node_config(main_root)
        work_mgr = get_singleton(work.WorkspaceWorkManager)
        pending_mgr = get_singleton(pending.WorkspacePendingManager)

        reg = get_singleton(role_registry.WorkspaceRegistry)
        role_guide_path: Optional[str] = None
        r_def: Optional[role_registry.RoleDefinition] = None
        is_fused = bool(meta and meta.get("fused_roles"))
        if role_name:
            try:
                r_def = reg.resolve_role_definition(role_name, repo_root=main_root)
                if r_def and r_def.guide_path:
                    role_guide_path = _resolve_workspace_guide_path(
                        ws_root, r_def.guide_path
                    )
                if r_def and r_def.fused_roles:
                    is_fused = True
            except Exception:
                pass

        round_started_at = src_metadata.current_utc_timestamp()
        if main_root and os.path.isdir(main_root) and main_root != ws_root:
            try:
                sync_svc = get_singleton(sync.WorkspaceSynchronizer)
                if not is_fused:
                    sync_svc.pull(
                        ws_root,
                        main_root,
                        role_name,
                        dir_scope=d_scope,
                        silent=True,
                        delete_missing=False,
                    )
                sync_svc.refresh_system_files(
                    ws_root, main_root, role_name, dir_scope=d_scope, silent=True
                )
            except (OSError, RuntimeError) as e:
                sys.stderr.write(f"Warning: automatic sync from main failed: {e}\n")
        elif meta and main_root == ws_root:
            sys.stderr.write(
                f"Warning: In role workspace '{ws_root}' but canonical main workspace could not be resolved. Inbound sync skipped.\n"
            )
        elif main_root and not os.path.isdir(main_root):
            sys.stderr.write(
                f"Warning: Canonical main workspace '{main_root}' is not an accessible directory. Inbound sync skipped.\n"
            )

        effective_max_feedback_chars: Optional[int] = None
        if meta and meta.get("max_feedback_chars"):
            try:
                effective_max_feedback_chars = int(meta["max_feedback_chars"])
            except (ValueError, TypeError):
                pass
        m_entry = _resolve_active_model_entry(meta, ws_root, main_root)
        if m_entry is not None and effective_max_feedback_chars is None:
            fb_chars = m_entry.get("max_feedback_chars")
            if fb_chars is not None:
                effective_max_feedback_chars = int(fb_chars)

        is_auditor = (
            is_auditor_role(role_name, repo_root=main_root) if role_name else False
        )
        ready_items: List[Dict[str, Any]] = []
        blocked_items: List[Dict[str, Any]] = []
        is_pending_relist = False

        if meta and not force and not is_fused and not is_auditor:
            pending_targets = pending_mgr.get_pending_work(ws_root)
            if pending_targets:
                still_dirty = [
                    pt
                    for pt in pending_targets
                    if pending_mgr.is_pending_target_dirty(
                        pt, ws_root, main_root=main_root, role_name=role_name
                    )
                ]
                if still_dirty:
                    is_pending_relist = True
                    for pt in still_dirty:
                        pt_reasons = list(
                            pending_mgr.get_pending_target_reasons(
                                pt, ws_root, main_root=main_root, role_name=role_name
                            )
                        )
                        contracts = list(
                            work_mgr.resolve_contract_files(
                                pt, ws_root, role_name=role_name
                            )
                        )
                        ready_items.append(
                            {
                                "unit_name": os.path.splitext(os.path.basename(pt))[0],
                                "role": role_name,
                                "target_file": pt,
                                "reasons": pt_reasons,
                                "contract_files": contracts,
                                "dependencies": [],
                            }
                        )
                else:
                    pending_mgr.clear_pending_work(ws_root)

        if not ready_items:
            eval_root = (
                main_root
                if (meta and main_root and os.path.isdir(main_root))
                else ws_root
            )
            main_scope = (
                str(meta.get("main_dir_scope") or "").strip("/") if meta else ""
            )
            eval_scope = (
                main_scope
                if (eval_root == main_root and main_scope)
                else d_scope
            )
            ready_items, blocked_items = _compute_role_work_queue(
                role_name, eval_scope, eval_root
            )
            if (
                ws_root != main_root
                and meta
                and main_scope
                and d_scope
                and main_scope != d_scope
            ):
                for it in ready_items:
                    tf = it.get("target_file", "")
                    if tf.startswith(main_scope + "/"):
                        it["target_file"] = d_scope + "/" + tf[len(main_scope) + 1 :]
                    it["dependencies"] = [
                        d_scope + "/" + dep[len(main_scope) + 1 :]
                        if dep.startswith(main_scope + "/")
                        else dep
                        for dep in it.get("dependencies", [])
                    ]
                    it["contract_files"] = [
                        d_scope + "/" + cf[len(main_scope) + 1 :]
                        if cf.startswith(main_scope + "/")
                        else cf
                        for cf in it.get("contract_files", [])
                    ]
                for it in blocked_items:
                    tf = it.get("target_file", "")
                    if tf.startswith(main_scope + "/"):
                        it["target_file"] = d_scope + "/" + tf[len(main_scope) + 1 :]

        ws_component_type = str(meta.get("component_type") or "").strip() if meta else ""
        if ws_component_type:
            ready_items = [
                it
                for it in ready_items
                if _target_component_type(str(it.get("target_file", "")))
                == ws_component_type
            ]
            blocked_items = [
                it
                for it in blocked_items
                if _target_component_type(str(it.get("target_file", "")))
                == ws_component_type
            ]

        should_auto_submit = bool(r_def is None or getattr(r_def, "auto_submit", True))
        if is_auditor and ready_items and should_auto_submit:
            marker = os.path.join(
                app_info.resolve_state_dir(ws_root), ".no_pending_work"
            )
            if os.path.isfile(marker):
                try:
                    os.remove(marker)
                except OSError:
                    pass

            pending_mgr.set_pending_work(
                ws_root, [it["target_file"] for it in ready_items]
            )
            sub_coord = get_singleton(submit.SubmissionCoordinator)
            failing_items: List[Dict[str, Any]] = []
            for it in ready_items:
                target_cand = it["target_file"]
                buf_out = io.StringIO()
                buf_err = io.StringIO()
                with redirect_stdout(buf_out), redirect_stderr(buf_err):
                    check_exit = self.run_check_files(
                        target=target_cand, repo_root=main_root
                    )
                if check_exit == 0:
                    outcome = sub_coord.submit_target_file(
                        target=target_cand,
                        repo_root=main_root,
                        workspace_root=ws_root,
                        role_name=role_name,
                    )
                    if outcome.accepted:
                        if outcome.message:
                            if hasattr(app_info, "append_log"):
                                app_info.append_log(
                                    target_cand, outcome.message, repo_root=main_root
                                )
                                if ws_root != main_root:
                                    try:
                                        app_info.append_log(
                                            target_cand,
                                            outcome.message,
                                            repo_root=ws_root,
                                        )
                                    except OSError:
                                        pass
                        print(
                            f"✔ [AUTO-SUBMIT] Pre-verification passed for '{target_cand}'. Automatically recorded {role_name.upper()} audit approval."
                        )
                    pending_mgr.remove_pending_target(ws_root, target_cand)
                else:
                    failing_items.append(it)

            ready_items = failing_items
            if ready_items:
                pending_mgr.set_pending_work(
                    ws_root, [it["target_file"] for it in ready_items]
                )
            else:
                pending_mgr.clear_pending_work(ws_root)

        print(
            f"\n=== {app_info.get_app_title()} Work Queue [Role: {(role_name or 'ALL').upper()} | Scope: {d_scope}] ==="
        )
        if not ready_items and not blocked_items:
            if meta:
                pending_mgr.clear_pending_work(ws_root)
            marker = os.path.join(
                app_info.resolve_state_dir(ws_root), ".no_pending_work"
            )
            try:
                with open(marker, "w", encoding="utf-8") as f:
                    f.write("0\n")
            except OSError:
                pass
            print(
                f"✔ CLEAN: All units in scope '{d_scope}' are clean for role '{role_name}'.\n"
            )
            print(
                "[ROUND CONCLUSION DIRECTIVE]\n"
                "You have 0 ready targets. All work assigned to your role in this round is resolved.\n"
                "CRITICAL ACTION: You MUST conclude your round immediately.\n"
                "DO NOT invoke any further tool calls (no bin/get_work, no ls, no dummy commands).\n"
                "Delivering text with zero tool calls is the required signal that completes your round.\n"
            )
            return 0

        effective_batch_size = batch_size
        if effective_batch_size is None and meta and meta.get("batch_size"):
            try:
                effective_batch_size = int(meta["batch_size"])
            except (ValueError, TypeError):
                pass
        if (
            effective_max_feedback_chars is None
            and meta
            and meta.get("max_feedback_chars")
        ):
            try:
                effective_max_feedback_chars = int(meta["max_feedback_chars"])
            except (ValueError, TypeError):
                pass
        m_entry = _resolve_active_model_entry(meta, ws_root, main_root)
        if m_entry is not None:
            if effective_batch_size is None:
                b_val = m_entry.get("batch_size")
                if b_val is not None:
                    effective_batch_size = int(b_val)
            if effective_max_feedback_chars is None:
                fb_chars = m_entry.get("max_feedback_chars")
                if fb_chars is not None:
                    effective_max_feedback_chars = int(fb_chars)

        total_ready = len(ready_items)
        remaining_count = 0
        if is_pending_relist:
            presented_items = ready_items
        elif (
            effective_batch_size is not None
            and effective_batch_size > 0
            and len(ready_items) > effective_batch_size
        ):
            remaining_count = len(ready_items) - effective_batch_size
            presented_items = ready_items[:effective_batch_size]
        else:
            presented_items = ready_items

        if meta:
            if presented_items:
                if not is_pending_relist:
                    pending_mgr.set_pending_work(
                        ws_root,
                        [it["target_file"] for it in presented_items],
                        assigned_at=round_started_at,
                    )
            else:
                pending_mgr.clear_pending_work(ws_root)

        if presented_items:
            print("  READY FOR EXECUTION (Prerequisites satisfied):")
            for item in presented_items:
                print(f"    • {item['target_file']} ({item['role']})")
                item_r_def = r_def if role_name else None
                if item.get("role") and item["role"] != role_name:
                    try:
                        item_r_def = reg.resolve_role_definition(
                            item["role"], repo_root=main_root
                        )
                    except Exception:
                        item_r_def = None
                item_guide = role_guide_path
                if item_r_def:
                    item_ctype = _target_component_type(item["target_file"])
                    ov = getattr(item_r_def, "component_overrides", {}).get(item_ctype)
                    raw_guide = (
                        ov.guide_path
                        if ov and ov.guide_path
                        else item_r_def.guide_path
                    )
                    if raw_guide:
                        item_guide = _resolve_workspace_guide_path(ws_root, raw_guide)
                if item_guide:
                    print(f"      Companion Guide to Follow:")
                    print(f"        - {item_guide} (workspace root path; do not prefix with scope)")
                if item.get("reasons"):
                    print("      Dirty Reasons:")
                    for r in _dedupe_dirty_reasons(item["reasons"], ws_root):
                        display_reason = r
                        if (
                            effective_max_feedback_chars is not None
                            and len(display_reason) > effective_max_feedback_chars
                        ):
                            display_reason = (
                                display_reason[:effective_max_feedback_chars]
                                + f"... [truncated: total {len(r)} chars]"
                            )
                        print(f"        - {display_reason}")
                if item.get("contract_files"):
                    print("      Contracts / Specifications to Read:")
                    for c in item["contract_files"]:
                        print(f"        - {c}")
                if item.get("dependencies"):
                    print("      Dependencies:")
                    for dep in item["dependencies"]:
                        print(f"        - {dep}")
                if is_auditor:
                    t_abs = os.path.join(ws_root, item["target_file"])
                    b_audit_tag = getattr(r_def, "audit_tag", None) if r_def else None
                    t_changes = _extract_scoped_changes(t_abs, audit_tag=b_audit_tag)
                    if t_changes:
                        print("      Changes Since Last Audit:")
                        for ch_line in t_changes:
                            print(f"        - {ch_line}")
                else:
                    seen_deps: set[str] = set()
                    for dep in list(item.get("contract_files") or ()) + list(
                        item.get("dependencies") or ()
                    ):
                        if dep in seen_deps or dep == item["target_file"]:
                            continue
                        seen_deps.add(dep)
                        dep_abs = os.path.join(ws_root, dep)
                        dep_changes = _extract_scoped_changes(dep_abs)
                        if dep_changes:
                            print(f"      Upstream Changes ({dep}):")
                            for ch_line in dep_changes:
                                print(f"        - {ch_line}")

        if remaining_count > 0:
            print(
                f"\n  ℹ NOTE: {remaining_count} additional ready unit(s) are deferred to subsequent batches."
            )

        if not presented_items and blocked_items:
            print("  BLOCKED (Waiting on prerequisites):")
            for item in blocked_items:
                print(f"    • {item['target_file']} ({item['role']})")
                if item.get("reasons"):
                    print("      Dirty Reasons:")
                    for r in _dedupe_dirty_reasons(item["reasons"], ws_root):
                        print(f"        - {r}")
                if item.get("blocked_reasons"):
                    print("      Blocked By:")
                    for br in item["blocked_reasons"]:
                        print(f"        - {br}")
                if item.get("dependencies"):
                    print("      Dependencies:")
                    for dep in item["dependencies"]:
                        print(f"        - {dep}")
                if is_auditor:
                    t_abs = os.path.join(ws_root, item["target_file"])
                    b_audit_tag = getattr(r_def, "audit_tag", None) if r_def else None
                    t_changes = _extract_scoped_changes(t_abs, audit_tag=b_audit_tag)
                    if t_changes:
                        print("      Changes Since Last Audit:")
                        for ch_line in t_changes:
                            print(f"        - {ch_line}")
                else:
                    seen_deps: set[str] = set()
                    for dep in list(item.get("contract_files") or ()) + list(
                        item.get("dependencies") or ()
                    ):
                        if dep in seen_deps or dep == item["target_file"]:
                            continue
                        seen_deps.add(dep)
                        dep_abs = os.path.join(ws_root, dep)
                        dep_changes = _extract_scoped_changes(dep_abs)
                        if dep_changes:
                            print(f"      Upstream Changes ({dep}):")
                            for ch_line in dep_changes:
                                print(f"        - {ch_line}")

        has_feedback = False
        if role_name:
            try:
                reg = get_singleton(role_registry.WorkspaceRegistry)
                r_def = reg.resolve_role_definition(role_name, repo_root=main_root)
                has_feedback = bool(
                    (
                        r_def.feedback_role_deps
                        if hasattr(r_def, "feedback_role_deps")
                        else ()
                    )
                    or (getattr(r_def, "star_feedback_role_deps", ()))
                )
            except Exception:
                has_feedback = is_auditor_role(role_name)

        marker = os.path.join(app_info.resolve_state_dir(ws_root), ".no_pending_work")
        if not presented_items:
            try:
                with open(marker, "w", encoding="utf-8") as f:
                    f.write("0\n")
            except OSError:
                pass
            if blocked_items:
                print(
                    "\n[ROUND CONCLUSION DIRECTIVE]\n"
                    "All targets are blocked waiting on upstream prerequisites and you have 0 ready targets.\n"
                    "CRITICAL ACTION: You MUST conclude your round immediately.\n"
                    "DO NOT invoke any further tool calls (no bin/get_work, no ls, no dummy commands).\n"
                    "Delivering text with zero tool calls is the required signal that completes your round.\n"
                )
            else:
                print(
                    "\n[ROUND CONCLUSION DIRECTIVE]\n"
                    "You have 0 ready targets. All work assigned to your role in this round is resolved.\n"
                    "CRITICAL ACTION: You MUST conclude your round immediately.\n"
                    "DO NOT invoke any further tool calls (no bin/get_work, no ls, no dummy commands).\n"
                    "Delivering text with zero tool calls is the required signal that completes your round.\n"
                )
        else:
            if os.path.isfile(marker):
                try:
                    os.remove(marker)
                except OSError:
                    pass
            if is_fused:
                fused_roles = (meta.get("fused_roles") or []) if meta else []
                fused_cmds = (
                    ", ".join(f"'bin/verify_{r}'" for r in fused_roles)
                    if fused_roles
                    else "prescribed 'bin/verify_*' micro-binaries"
                )
                print(
                    f"\nACTIONABLE NEXT STEP: Read contracts and companion guides, implement targets, "
                    f"verify with {fused_cmds}, complete arbiter self-audits, and report completion when all checks pass (do NOT run bin/submit).\n"
                )
            elif is_auditor:
                if not should_auto_submit:
                    print(
                        "\nACTIONABLE NEXT STEP: Perform semantic audit against contracts and companion guide; "
                        "if defects exist, stage 'bin/blame <culprit_file> \"<critique>\"' and commit via 'bin/submit <target>' "
                        "(or 'bin/fail <target_file> \"<reason>\"' on unresolvable spec defects); "
                        "if all audited contracts hold, approve via 'bin/submit <target>'. Follow the post-submit directive (stop immediately if all assigned targets are resolved).\n"
                    )
                else:
                    blame_clause = (
                        "; stage blame attribution via 'bin/blame <culprit_file> \"<critique>\"', then run 'bin/submit <target>' to commit blame"
                        if has_feedback
                        else ""
                    )
                    print(
                        f"\nACTIONABLE NEXT STEP: Verification checks failed. Run 'bin/check_files' to inspect the triage summary and failure diagnostics{blame_clause} (or 'bin/fail <target_file> \"<reason>\"' on unresolvable impasse). Follow the post-submit directive once submitted.\n"
                    )
            else:
                blame_clause = (
                    " (or 'bin/reject <file> \"<reason>\"' if feedback is rejected without modifying code, or 'bin/blame <culprit_contract> \"<critique>\"' if upstream contract is defective)"
                    if has_feedback
                    else " (or 'bin/submit <file>' if no changes)"
                )
                print(
                    f"\nACTIONABLE NEXT STEP: Read contracts and companion guide, implement changes, verify with 'bin/check_files', then run 'bin/submit <file> --kind <new|contract|behavior|fix|refactor> --delta \"<=250 chars>\" --why \"<=160 chars>\" [--scope \"<symbols>\"]'{blame_clause} (or 'bin/fail <target_file> \"<reason>\"' on unresolvable impasse).\n"
                )
        if ready_items:
            try:
                prov = get_singleton(provision.WorkspaceProvisioner)
                prov.lock_workspace_directories(
                    ws_root,
                    role_name=role_name,
                    dir_scope=d_scope,
                    repo_root=main_root,
                )
            except Exception:
                pass
        return 0

    # Contract: Executes role-specific verification checks, linters, and type checking for targets, regenerating if missing.
    def run_check_files(
        self,
        target: Optional[str] = None,
        repo_root: Optional[str] = None,
    ) -> int:
        """Executes role-specific verification checks, linters, and type checking for targets."""
        ws_root = os.path.realpath(find_workspace_root())
        meta = get_current_role_metadata()
        if not meta or not (meta.get("role_name") or meta.get("role")):
            if target:
                raise ValueError(
                    f"Cannot run check_files: no role defined for workspace '{ws_root}'."
                )
            print("No pending or specified targets to check.")
            return 0
        role_name = (
            str(meta.get("role_name") or meta.get("role") or "")
            .split(":")[-1]
            .strip()
            .lower()
        )
        main_root = _resolve_main_root(ws_root, meta, repo_root)
        _ensure_cli_node_config(main_root)
        d_scope = (meta.get("dir_scope") or meta.get("parts_dir", "")) if meta else ""
        if not d_scope:
            try:
                for entry in os.listdir(ws_root):
                    if os.path.isdir(
                        os.path.join(ws_root, entry, "parts")
                    ) and not entry.startswith((".", "bazel-", "venv")):
                        d_scope = entry
                        break
            except OSError:
                pass

        is_fused = bool(meta and meta.get("fused_roles"))
        pending_mgr = get_singleton(pending.WorkspacePendingManager)
        pending_targets = list(pending_mgr.get_pending_work(ws_root))
        marker = os.path.join(app_info.resolve_state_dir(ws_root), ".no_pending_work")
        has_no_work_marker = os.path.isfile(marker)

        if not is_fused:
            if not target:
                if has_no_work_marker:
                    print(
                        "Error: No pending work assigned to this role workspace.\n"
                        "Call bin/get_work first to acquire work, or conclude the round if all work is resolved."
                    )
                    return 1
                if not pending_targets:
                    print("No pending or specified targets to check.")
                    return 0
            else:
                norm_tgt = target.strip().lstrip("/").replace("\\", "/")
                tgt_stem = _normalize_unit_stem(norm_tgt)
                matched = any(
                    norm_tgt == pt.strip().lstrip("/").replace("\\", "/")
                    or norm_tgt.endswith(
                        f"/{pt.strip().lstrip('/').replace('\\', '/')}"
                    )
                    or pt.strip()
                    .lstrip("/")
                    .replace("\\", "/")
                    .endswith(f"/{norm_tgt}")
                    or (tgt_stem and _normalize_unit_stem(pt) == tgt_stem)
                    for pt in pending_targets
                )
                if not matched:
                    if not _is_target_owned_by_role(
                        target, ws_root, main_root, meta, role_name, dir_scope=d_scope
                    ):
                        if pending_targets:
                            print(
                                f"Error: Target '{target}' is not in the assigned pending work for this role workspace.\n"
                                f"Call bin/get_work to view assigned pending targets."
                            )
                        elif has_no_work_marker:
                            print(
                                "Error: No pending work assigned to this role workspace.\n"
                                "Call bin/get_work first to acquire work, or conclude the round if all work is resolved."
                            )
                        else:
                            clean_r = (
                                role_name.split(":")[-1].strip().lower()
                                if role_name
                                else ""
                            )
                            print(
                                f"Error: Target '{target}' is not owned by role '{clean_r}'.\n"
                                f"Call bin/get_work to view assigned pending targets."
                            )
                        return 1

        targets_to_check: List[str] = []
        if target:
            targets_to_check.append(target)
        else:
            targets_to_check.extend(pending_targets)

        if not targets_to_check:
            print("No pending or specified targets to check.")
            return 0

        # Pull inbound changes from canonical main repository before running checks
        if main_root and os.path.isdir(main_root) and main_root != ws_root:
            try:
                sync_svc = get_singleton(sync.WorkspaceSynchronizer)
                if not is_fused:
                    sync_svc.pull(
                        ws_root,
                        main_root,
                        role_name,
                        dir_scope=d_scope,
                        silent=True,
                        delete_missing=False,
                    )
                sync_svc.refresh_system_files(
                    ws_root, main_root, role_name, dir_scope=d_scope, silent=True
                )
            except (OSError, RuntimeError) as e:
                sys.stderr.write(f"Warning: automatic sync from main failed: {e}\n")

        failed_count = 0
        effective_max_failures = _resolve_effective_max_failures(
            meta, ws_root, main_root
        )

        integrity_err = _verify_and_revert_readonly_integrity(
            ws_root, main_root, role_name, dir_scope=d_scope
        )
        if integrity_err:
            print(f"[FAIL] Workspace integrity check failed:\n  {integrity_err}")
            return 1

        submit_coord = get_singleton(submit.SubmissionCoordinator)
        for cand in targets_to_check:
            target_path, unit_name = submit_coord.resolve_submit_target(
                cand, ws_root, role_name, d_scope
            )
            if not target_path or not os.path.isfile(target_path):
                target_path, unit_name = submit_coord.resolve_submit_target(
                    cand, main_root, role_name, d_scope
                )

            if not target_path or not os.path.isfile(target_path):
                regen_reg = get_singleton(role_registry.WorkspaceRegistry)
                regen_def = regen_reg.resolve_role_definition(
                    role_name, repo_root=main_root
                )
                if (
                    regen_def.template
                    or regen_def.template_command
                    or any(
                        ov.template_command
                        for ov in getattr(regen_def, "component_overrides", {}).values()
                    )
                ):
                    regen_mgr = get_singleton(work.WorkspaceWorkManager)
                    regen_mgr.compute_role_work_queue(role_name, d_scope, ws_root)
                    target_path, unit_name = submit_coord.resolve_submit_target(
                        cand, ws_root, role_name, d_scope
                    )

            if not target_path or not os.path.isfile(target_path):
                print(f"Error: Target '{cand}' not found on disk.")
                failed_count += 1
                continue

            ref_root = ws_root if target_path.startswith(ws_root) else main_root
            part_dir, u_name, _ = submit_coord.parse_unit_from_file_path(
                target_path, ref_root
            )

            active_unit = u_name or unit_name
            target_basename = os.path.basename(target_path)
            unit_for_ctype = (
                active_unit[:-9]
                if active_unit and active_unit.endswith("_pretense")
                else active_unit
            )
            active_ctype = _classify_unit_type(unit_for_ctype) if unit_for_ctype else ""
            target_kind = (
                active_ctype if target_basename.endswith("_pretense.py") else ""
            )
            target_label = (
                f"{active_unit} [{target_kind}] ({target_basename})"
                if target_kind
                else active_unit
            )

            print(
                f"=== Checking {target_label} (role: {role_name}, part: {part_dir}) ==="
            )
            unit_failed = False
            semantic_audit_only = False

            reg = get_singleton(role_registry.WorkspaceRegistry)
            r_def = reg.resolve_role_definition(role_name, repo_root=main_root)
            ov = getattr(r_def, "component_overrides", {}).get(active_ctype)
            cmd_tmpl = (
                ov.verify_template
                if ov and ov.verify_template
                else r_def.verify_template
            )
            if not cmd_tmpl or cmd_tmpl.strip().startswith("#"):
                semantic_audit_only = True
                print(
                    f"[SEMANTIC_AUDIT_REQUIRED] Role '{role_name}' is purely semantic with no mechanistic checks for {active_unit}; "
                    "audit manually against the specification."
                )
            else:
                formatted_cmd = cmd_tmpl.format(
                    unit_dir=part_dir,
                    unit_name=active_unit,
                    max_failures=effective_max_failures,
                    maxfail_arg=f"--maxfail={effective_max_failures}",
                )
                if "run_cross_tests.py" in formatted_cmd and not os.path.isfile(
                    os.path.join(ws_root, "bin", "run_cross_tests.py")
                ):
                    cand_cross = (
                        os.path.join(main_root, "bin", "run_cross_tests.py")
                        if main_root
                        else ""
                    )
                    if cand_cross and os.path.isfile(cand_cross):
                        os.makedirs(os.path.join(ws_root, "bin"), exist_ok=True)
                        shutil.copy2(
                            cand_cross,
                            os.path.join(ws_root, "bin", "run_cross_tests.py"),
                        )
                env = dict(os.environ)
                if "pytest" in cmd_tmpl or "pytest" in formatted_cmd:
                    existing_addopts = env.get("PYTEST_ADDOPTS", "")
                    if (
                        "--maxfail" not in existing_addopts
                        and "--maxfail" not in formatted_cmd
                    ):
                        env["PYTEST_ADDOPTS"] = (
                            f"{existing_addopts} --maxfail={effective_max_failures}".strip()
                        )
                env["BUILD_WORKSPACE_DIRECTORY"] = ws_root
                if "UV_PROJECT" not in env and main_root:
                    env["UV_PROJECT"] = main_root
                if "UV_CACHE_DIR" not in env:
                    env["UV_CACHE_DIR"] = "/tmp/uv_cache"
                extra_paths: list[str] = []
                if part_dir:
                    part_abs = os.path.abspath(
                        part_dir
                        if os.path.isabs(part_dir)
                        else os.path.join(ws_root, part_dir)
                    )
                    part_parent = os.path.dirname(part_abs)
                    if (
                        os.path.isdir(part_parent)
                        and os.path.basename(part_parent) == "parts"
                    ):
                        extra_paths.append(part_parent)
                        scope_dir = os.path.dirname(part_parent)
                        if os.path.isdir(scope_dir):
                            extra_paths.append(scope_dir)

                # Dynamic PYTHONPATH assembly strictly bounded to role workspace, isolating from canonical root.
                if hasattr(app_info, "assemble_pythonpath_str"):
                    env["PYTHONPATH"] = app_info.assemble_pythonpath_str(
                        repo_root=main_root,
                        ws_root=ws_root,
                        extra_paths=extra_paths,
                        existing_pythonpath=env.get("PYTHONPATH"),
                        isolate_from_repo_root=bool(main_root),
                    )
                else:
                    pypaths: list[str] = [ws_root] if ws_root else []
                    if "PYTHONPATH" in env:
                        pypaths.extend(
                            p
                            for p in env["PYTHONPATH"].split(os.pathsep)
                            if p and p not in pypaths
                        )
                    env["PYTHONPATH"] = os.pathsep.join(pypaths)
                env["PATH"] = (
                    os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
                )

                cmd_timeout = getattr(app_info, "get_verify_timeout", lambda: 120.0)()
                timeout_env_key = (
                    f"{getattr(app_info, 'ENV_PREFIX', 'AUTOFAB')}_VERIFY_TIMEOUT"
                )
                if timeout_env_key not in env:
                    env[timeout_env_key] = str(cmd_timeout)
                try:
                    res = subprocess.run(
                        formatted_cmd,
                        shell=True,
                        cwd=ws_root,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=cmd_timeout,
                    )
                    if res.returncode != 0:
                        clean_out = _strip_arbiter_reminders(res.stdout, ws_root=ws_root)
                        clean_err = _strip_arbiter_reminders(res.stderr, ws_root=ws_root)
                        combined_output = f"{clean_out}\n{clean_err}".strip()
                        if combined_output:
                            print(
                                f"[FAIL] Verification failed for {active_unit}:\n{combined_output}"
                            )
                        else:
                            print(f"[FAIL] Verification failed for {active_unit}")
                        unit_failed = True
                        if (
                            is_auditor_role(role_name, repo_root=main_root)
                            or "coverage" in role_name
                            or "qa" in role_name
                        ):
                            _print_triage_summary(
                                ws_root=ws_root,
                                target_path=target_path,
                                active_unit=active_unit,
                                part_dir=part_dir,
                                role_name=role_name,
                                stdout=clean_out,
                                stderr=clean_err,
                                is_timeout=False,
                                main_root=main_root,
                            )
                    else:
                        if r_def.verification_success_message:
                            try:
                                msg = r_def.verification_success_message.format(
                                    unit_name=active_unit, unit_dir=part_dir
                                )
                            except (KeyError, ValueError, IndexError):
                                msg = r_def.verification_success_message
                            print(f"[OK] {msg}")
                        else:
                            print(f"[OK] Verification passed for {active_unit}")
                except subprocess.TimeoutExpired as exc:
                    out_text = (
                        exc.stdout.decode("utf-8", errors="replace")
                        if isinstance(exc.stdout, bytes)
                        else (exc.stdout or "")
                    )
                    err_text = (
                        exc.stderr.decode("utf-8", errors="replace")
                        if isinstance(exc.stderr, bytes)
                        else (exc.stderr or "")
                    )
                    clean_out = _strip_arbiter_reminders(out_text)
                    clean_err = _strip_arbiter_reminders(err_text)
                    diagnostic_parts = [
                        f"[FAIL] Verification timed out after {cmd_timeout:.1f}s for {active_unit} (possible infinite loop or deadlock detected in code under test).",
                        "NOTE: This execution timeout is a verification failure in the library or test code, NOT an infrastructure error.",
                        "Action: Diagnose the hanging method or infinite loop and issue a blame against the culprit file.",
                    ]
                    if clean_out:
                        diagnostic_parts.append(f"STDOUT:\n{clean_out}")
                    if clean_err:
                        diagnostic_parts.append(f"STDERR:\n{clean_err}")
                    print("\n".join(diagnostic_parts))
                    unit_failed = True
                    if (
                        is_auditor_role(role_name, repo_root=main_root)
                        or "coverage" in role_name
                        or "qa" in role_name
                    ):
                        _print_triage_summary(
                            ws_root=ws_root,
                            target_path=target_path,
                            active_unit=active_unit,
                            part_dir=part_dir,
                            role_name=role_name,
                            stdout=out_text,
                            stderr=err_text,
                            is_timeout=True,
                            timeout_sec=cmd_timeout,
                            main_root=main_root,
                        )

            if unit_failed:
                failed_count += 1
                record_check_executed(ws_root, target_path, passed=False)
            else:
                record_check_executed(ws_root, target_path, passed=True)
                if semantic_audit_only:
                    print(
                        f"[SKIPPED] No mechanistic verification checks ran for '{active_unit}'; manual semantic audit required."
                    )
                elif not is_auditor_role(role_name, repo_root=main_root):
                    print(
                        f"[PASSED] All local verification checks passed for '{active_unit}'. "
                        f"Other checks to verify feedback or changes resolution will be performed after bin/submit is called."
                    )
                else:
                    print(
                        f"[PASSED] All verification checks passed for '{active_unit}'."
                    )

        if (
            failed_count == 0
            and os.path.isdir(os.path.join(ws_root, ".git"))
            and not is_auditor_role(role_name, repo_root=main_root)
        ):
            try:
                subprocess.run(
                    ["git", "add", "-A"],
                    cwd=ws_root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                status_res = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=ws_root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                if status_res.stdout.strip():
                    checked_label = ", ".join(targets_to_check)
                    subprocess.run(
                        [
                            "git",
                            "commit",
                            "-m",
                            f"Checkpoint: verified {checked_label}",
                        ],
                        cwd=ws_root,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
            except Exception:
                pass

        return 1 if failed_count > 0 else 0

    # Contract: Returns True if the target has been checked via check_files since its last modification.
    def is_checked_since_modification(
        self,
        ws_root: str,
        target_path: str,
    ) -> bool:
        return _is_checked_since_modification(ws_root, target_path)

    # Contract: Records file verification execution and content hash in state directory (.last_check_files.json).
    def record_check_executed(
        self,
        ws_root: str,
        target_path: str,
        passed: bool,
    ) -> None:
        record_check_executed(ws_root, target_path, passed)


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T11:00:00Z
# LAST_CHANGED: 2026-11-11T23:00:00Z
# CHANGE: Evaluate canonical main_dir_scope when discovering work from main in isolated workspaces
# COVERAGE_AUDIT: 2026-10-18T19:13:51Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__

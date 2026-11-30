"""Low-level implementation for subagent_coordinator_impl."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

try:
    import tomllib  # type: ignore
except ImportError:
    try:
        import tomli as tomllib  # type: ignore
    except ImportError:
        tomllib = None  # type: ignore

from support.lib.lifecycle import auto_initialize, get_singleton, singleton
from support.lib import app_info
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.workspace_cli.lib import pending, work
from autofab.parts.workspace.lib import (
    provision,
    role_registry,
    sync,
)
from . import subagent_coordinator


# Contract: __orphan__ - MUST dynamically resolve subagent batch sizes, conversation token limits, and maximum unproductive rounds thresholds from model configurations.
def resolve_model_parameters(
    repo_root: str,
    model_name: Optional[str] = None,
) -> Tuple[Optional[int], Optional[int], Optional[int], Optional[int]]:
    """Resolves (subagent_batch_size, conversation_max_tokens, max_unproductive_rounds, concurrent_subagents) from model_configs.toml."""
    if tomllib is None:
        return None, None, None, None
    cfg_path = os.path.join(repo_root, "model_configs.toml")
    if not os.path.isfile(cfg_path):
        env_cfg = app_info.get_model_config_file()
        if env_cfg and os.path.isfile(env_cfg):
            cfg_path = env_cfg
        elif model_name:
            candidates = [
                os.path.join(os.path.dirname(repo_root), "model_configs.toml"),
            ]
            candidates.extend(app_info.get_candidate_user_model_config_files())
            candidates.append(app_info.get_template_model_config_file())
            for cand in candidates:
                if cand and os.path.isfile(cand):
                    cfg_path = cand
                    break
        else:
            return None, None, None, None

    if not cfg_path or not os.path.isfile(cfg_path):
        return None, None, None, None
    try:
        with open(cfg_path, "rb") as f:
            cfg = tomllib.load(f)
    except Exception:
        return None, None, None, None

    global_unproductive: Optional[int] = None
    u_top = cfg.get("max_unproductive_rounds")
    if u_top is not None:
        try:
            global_unproductive = int(u_top)
        except (ValueError, TypeError):
            pass

    models_dict = cfg.get("models", {})
    if not isinstance(models_dict, dict):
        return None, None, global_unproductive, None

    target = model_name or cfg.get("default")
    if not target or not isinstance(target, str):
        return None, None, global_unproductive, None

    target_clean = target.strip().lower()
    matched_data = None

    for k, v in models_dict.items():
        if k.lower() == target_clean and isinstance(v, dict):
            matched_data = v
            break

    if matched_data is None:
        for k, v in models_dict.items():
            if not isinstance(v, dict):
                continue
            m_field = str(v.get("model", "")).lower().strip()
            if (
                m_field
                and (
                    target_clean == m_field
                    or target_clean in m_field
                    or m_field in target_clean
                )
            ) or target_clean in k.lower():
                matched_data = v
                break

    if matched_data is None:
        return None, None, global_unproductive, None

    resolved_batch: Optional[int] = None
    b_val = matched_data.get("subagent_batch_size") or matched_data.get("batch_size")
    if b_val is not None:
        try:
            resolved_batch = int(b_val)
        except (ValueError, TypeError):
            pass

    resolved_tokens: Optional[int] = None
    t_val = matched_data.get("conversation_max_tokens")
    if t_val is not None:
        try:
            resolved_tokens = int(t_val)
        except (ValueError, TypeError):
            pass

    resolved_unproductive = global_unproductive
    u_val = matched_data.get("max_unproductive_rounds")
    if u_val is not None:
        try:
            resolved_unproductive = int(u_val)
        except (ValueError, TypeError):
            pass

    resolved_concurrent: Optional[int] = None
    c_val = matched_data.get("concurrent_subagents")
    if c_val is None:
        creds_file = app_info.get_user_credentials_file()
        if os.path.isfile(creds_file):
            try:
                with open(creds_file, "rb") as cf:
                    c_data = tomllib.load(cf)
                if isinstance(c_data, dict):
                    c_val = c_data.get("concurrent_subagents")
                    if (
                        c_val is None
                        and "models" in c_data
                        and isinstance(c_data["models"], dict)
                    ):
                        m_c = c_data["models"].get(target) or c_data["models"].get(
                            target_clean
                        )
                        if isinstance(m_c, dict):
                            c_val = m_c.get("concurrent_subagents")
            except Exception:
                pass

    if c_val is not None:
        try:
            resolved_concurrent = int(c_val)
        except (ValueError, TypeError):
            raise ValueError(
                f"Invalid concurrent_subagents={c_val}; only 1 is supported."
            )
        if resolved_concurrent != 1:
            raise ValueError(
                f"Invalid concurrent_subagents={resolved_concurrent}; only 1 is supported."
            )
        harness_val = str(matched_data.get("harness", "")).lower().strip()
        if harness_val == "antigravity":
            raise ValueError(
                f"Model '{target}' uses antigravity harness; concurrent_subagents cannot be set for antigravity models."
            )

    return resolved_batch, resolved_tokens, resolved_unproductive, resolved_concurrent


_resolve_model_parameters = resolve_model_parameters


def _persist_batch_size(ws_dir: str, batch_size: int) -> None:
    """Updates batch_size in role descriptor in the role workspace."""
    descriptors = app_info.get_role_descriptors()

    for desc in descriptors:
        meta_p = os.path.join(ws_dir, desc)
        if not os.path.isfile(meta_p):
            continue
        try:
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if isinstance(meta, dict):
                meta["batch_size"] = batch_size
                with open(meta_p, "w", encoding="utf-8") as f:
                    json.dump(meta, f, indent=2)
        except Exception:
            pass


def _extract_blame_fingerprint(
    workspace_dir: str,
    blamed_targets: Sequence[str],
    repo_root: Optional[str] = None,
) -> Tuple[Tuple[str, ...], str]:
    """Computes a deterministic fingerprint of blamed targets and critique content."""
    sorted_targets = tuple(sorted(blamed_targets))
    critique_parts: List[str] = []
    for cand in app_info.get_blame_buffer_filenames():
        buf_p = os.path.join(workspace_dir, cand)
        if os.path.isfile(buf_p):
            try:
                with open(buf_p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            crit = (
                                (item.get("explanation") or item.get("critique") or "")
                                .strip()
                                .lower()
                            )
                            if crit:
                                critique_parts.append(crit)
            except Exception:
                pass
    if not critique_parts:
        base_dir = repo_root or workspace_dir
        for rel_t in sorted_targets:
            t_path = os.path.join(base_dir, rel_t) if not os.path.isabs(rel_t) else rel_t
            if os.path.isfile(t_path):
                try:
                    with open(t_path, "r", encoding="utf-8") as f:
                        content = f.read()
                    for line in content.splitlines():
                        stripped = line.strip()
                        if stripped.startswith("# - [from:") or stripped.startswith("- [from:"):
                            critique_parts.append(stripped.lower())
                except Exception:
                    pass
    if not critique_parts:
        log_name = f".{getattr(app_info, 'APP_NAME', 'autofab')}.log"
        log_path = os.path.join(workspace_dir, log_name)
        if os.path.isfile(log_path):
            try:
                latest_by_target: Dict[str, str] = {}
                target_set = set(sorted_targets)
                with open(log_path, "r", encoding="utf-8", errors="replace") as lf:
                    for line in lf:
                        stripped = line.strip()
                        if not stripped.startswith("[BLAME]"):
                            continue
                        rest = stripped[len("[BLAME]") :].strip()
                        if ": " in rest:
                            t_key, crit = rest.split(": ", 1)
                            t_key = t_key.strip()
                            if not target_set or t_key in target_set:
                                latest_by_target[t_key] = crit.strip().lower()
                for t_key in sorted(latest_by_target):
                    if latest_by_target[t_key]:
                        critique_parts.append(latest_by_target[t_key])
            except Exception:
                pass
    critique_str = " ".join(sorted(critique_parts))
    critique_hash = (
        hashlib.sha256(critique_str.encode("utf-8")).hexdigest()[:16]
        if critique_str
        else ""
    )
    return (sorted_targets, critique_hash)


def _split_role_key(role_key: str) -> tuple[str, Optional[str]]:
    if ":" in role_key:
        base, ctype = role_key.rsplit(":", 1)
        if ctype in ("interface", "implementation"):
            return base, ctype
    return role_key, None


def _target_component_type(target_file: str) -> str:
    stem = os.path.splitext(os.path.basename(target_file))[0]
    for sfx in ("_pretense", "_test"):
        if stem.endswith(sfx):
            stem = stem[: -len(sfx)]
            break
    if stem.endswith("_ext"):
        return "external"
    if stem.endswith("_asm"):
        return "assembly"
    if stem.endswith("_impl"):
        return "implementation"
    return "interface"


def _get_upstream_roles_for_role(r_name: str, reg: Any, repo_root: str) -> Set[str]:
    """Dynamically resolves transitive upstream roles that the given role depends on."""
    visited: Set[str] = set()
    base_key, _ = _split_role_key(r_name)
    clean_r = base_key.split(":")[-1].strip().lower()

    def dfs(r: str) -> None:
        try:
            r_def = reg.resolve_role_definition(r, repo_root=repo_root)
        except Exception:
            return
        dep_labels = (
            list(getattr(r_def, "role_deps", ()) or ())
            + list(getattr(r_def, "feedback_role_deps", ()) or ())
            + list(getattr(r_def, "star_role_deps", ()) or ())
            + list(getattr(r_def, "silent_role_deps", ()) or ())
        )
        for d in dep_labels:
            d_name = d.split(":")[-1].strip().lower()
            if d_name != r and d_name not in visited:
                visited.add(d_name)
                dfs(d_name)

    dfs(clean_r)
    return visited


def _extract_unit_keys(target_path: str) -> Set[Tuple[str, str]]:
    """Extracts unit keys (part_dir, unit_name) associated with a target file path."""
    clean = target_path.replace("\\", "/")
    parent_dir = os.path.dirname(clean)
    part_dir = os.path.dirname(parent_dir)
    fname = os.path.basename(clean)
    stem = os.path.splitext(fname)[0]
    for suffix in ("_test", "_pretense"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    keys = {(part_dir, stem)}
    if stem.endswith("_impl"):
        keys.add((part_dir, stem[:-5]))
    return keys


def _collect_units_for_paths(paths: Sequence[str]) -> Set[Tuple[str, str]]:
    """Collects all unit keys across a sequence of target file paths."""
    units: Set[Tuple[str, str]] = set()
    for p in paths:
        units.update(_extract_unit_keys(p))
    return units


def _archive_workspace_logs(
    ws_dir: str, dir_scope: str, role_name: str, repo_root: str
) -> None:
    """Preserves .autofab.log and *.log from a role workspace into the mirrored scope's logs/ directory before decommission."""
    if not os.path.isdir(ws_dir):
        return
    clean_scope = dir_scope.strip("/")
    safe_role = role_name.replace(":", "_").replace("/", "_")
    scope_dir = os.path.join(repo_root, clean_scope) if clean_scope else ""
    if scope_dir and os.path.isdir(scope_dir):
        dest_dir = os.path.join(scope_dir, "logs", safe_role)
    else:
        sanitized_scope = clean_scope.replace("/", "_") or "root"
        dest_dir = os.path.join(
            repo_root, "logs", "role_workspaces", sanitized_scope, safe_role
        )
    try:
        for fname in os.listdir(ws_dir):
            if fname == ".autofab.log" or fname.endswith(".log"):
                src = os.path.join(ws_dir, fname)
                if os.path.isfile(src):
                    os.makedirs(dest_dir, exist_ok=True)
                    shutil.copy2(src, os.path.join(dest_dir, fname))
    except OSError:
        pass


def _delete_dir_robust(path: str) -> None:
    """Robustly deletes a directory tree, making all files and directories writable first."""
    if not os.path.exists(path):
        return
    try:
        os.chmod(path, 0o777)
    except OSError:
        pass
    for dirpath, dirs, files in os.walk(path, followlinks=False):
        for d in dirs:
            dp = os.path.join(dirpath, d)
            if not os.path.islink(dp):
                try:
                    os.chmod(dp, 0o777)
                except OSError:
                    pass
        for f in files:
            fp = os.path.join(dirpath, f)
            if not os.path.islink(fp):
                try:
                    os.chmod(fp, 0o666)
                except OSError:
                    pass

    def _onexc(func: Any, p: str, exc_info: Any) -> None:
        try:
            os.chmod(p, 0o777)
            func(p)
        except OSError:
            pass

    try:
        shutil.rmtree(path, onexc=_onexc)
    except TypeError:
        shutil.rmtree(path, ignore_errors=True)


@singleton
class SubagentCoordinator(subagent_coordinator.SubagentCoordinator):
    """Realizes zero-execution multi-agent workspace coordination across execution waves."""


    # Contract: discover ready dirty roles unblocked by upstream prerequisites across directory scope
    # Contract: commission absent workspace directory via WorkspaceProvisioner
    # Contract: separate sequential specification roles into single-role waves
    # Contract: combine independent unblocked implementation roles into parallel waves
    # Contract: return sequence of execution waves containing role dispatch directives
    def compute_execution_waves(
        self,
        dir_scope: str,
        target_role: Optional[str] = None,
        repo_root: Optional[str] = None,
        batch_size: Optional[int] = None,
    ) -> Sequence[Sequence[subagent_coordinator.RoleDispatch]]:
        """Evaluates DAG queues and groups unblocked ready roles into execution waves."""
        reg = get_singleton(role_registry.WorkspaceRegistry)
        work_mgr = get_singleton(work.WorkspaceWorkManager)

        root = repo_root or reg.discover_repository_root()
        all_roles = reg.list_roles(repo_root=root, dir_scope=dir_scope)
        if target_role:
            target_clean = target_role.strip().lower()
            matching_idx = None
            for idx, r_entry in enumerate(all_roles):
                r_name = (
                    r_entry.role_name if hasattr(r_entry, "role_name") else str(r_entry)
                )
                if r_name.lower() == target_clean:
                    matching_idx = idx
                    break
            if matching_idx is not None:
                all_roles = all_roles[: matching_idx + 1]

        ready_dispatches: Dict[str, subagent_coordinator.RoleDispatch] = {}
        role_definitions: Dict[str, role_registry.RoleDefinition] = {}

        for r_entry in all_roles:
            role = r_entry.role_name if hasattr(r_entry, "role_name") else str(r_entry)
            r_def = (
                r_entry
                if hasattr(r_entry, "role_name")
                else reg.resolve_role_definition(role, repo_root=root)
            )
            role_definitions[role] = r_def
            ready_items, _ = work_mgr.compute_role_work_queue(
                role, dir_scope=dir_scope, repo_root=root
            )
            if ready_items:
                target_paths = [item.target_file for item in ready_items]
                if batch_size is not None and batch_size > 0:
                    target_paths = target_paths[:batch_size]

                ws_dir = reg.compute_workspace_dir(
                    role, dir_scope=dir_scope, repo_root=root
                )
                if not os.path.isdir(ws_dir) or not os.path.isdir(
                    os.path.join(ws_dir, "bin")
                ):
                    prov = get_singleton(provision.WorkspaceProvisioner)
                    prov.commission(role, dir_scope=dir_scope, repo_root=root)

                ws_scope = dir_scope.strip("/").split("/")[-1] if dir_scope else ""
                ws_target_paths = target_paths
                if dir_scope and ws_scope and dir_scope != ws_scope:
                    ws_target_paths = []
                    for tp in target_paths:
                        if tp.startswith(dir_scope + "/"):
                            ws_target_paths.append(
                                ws_scope + "/" + tp[len(dir_scope) + 1 :]
                            )
                        elif tp.startswith("//" + dir_scope + "/"):
                            ws_target_paths.append(
                                "//" + ws_scope + "/" + tp[len("//" + dir_scope) + 1 :]
                            )
                        else:
                            ws_target_paths.append(tp)

                dispatch = subagent_coordinator.RoleDispatch(
                    role_name=role,
                    workspace_dir=ws_dir,
                    dir_scope=ws_scope,
                    ready_targets=tuple(ws_target_paths),
                    batch_size=batch_size,
                    task_prompt="",
                )
                ready_dispatches[role] = dispatch

        if not ready_dispatches:
            return ()

        # Partition roles:
        # Roles without stub_role_deps are sequential specification roles -> single-role waves.
        # Roles with stub_role_deps are parallelizable implementation roles -> grouped parallel wave.
        sequential_roles: List[str] = []
        parallel_roles: List[str] = []

        for role in ready_dispatches:
            r_def = role_definitions[role]
            if r_def.stub_role_deps:
                parallel_roles.append(role)
            else:
                sequential_roles.append(role)

        # Topological sorting for sequential roles based on role dependencies
        ordered_sequential: List[str] = []
        visited: Set[str] = set()
        visiting: Set[str] = set()

        def visit(r: str) -> None:
            if r in visited:
                return
            if r in visiting:
                return  # Break dependency cycles defensively
            visiting.add(r)
            r_def = role_definitions.get(r)
            if r_def:
                deps = set(r_def.role_deps) | set(r_def.star_role_deps)
                for dep in deps:
                    if dep in ready_dispatches and dep in sequential_roles:
                        visit(dep)
            visiting.remove(r)
            visited.add(r)
            ordered_sequential.append(r)

        for r in sequential_roles:
            visit(r)

        waves: List[Sequence[subagent_coordinator.RoleDispatch]] = []
        # Each sequential role forms its own wave
        for r in ordered_sequential:
            waves.append((ready_dispatches[r],))

        # Parallel roles cluster into a single parallel wave
        if parallel_roles:
            parallel_wave = tuple(ready_dispatches[r] for r in parallel_roles)
            waves.append(parallel_wave)

        return tuple(waves)

    # Contract: dispatch each role directive through harness.dispatch_role
    # Contract: await completion of each dispatched role through harness.await_role
    # Contract: return sequence of role round results
    def run_wave(
        self,
        wave: Sequence[subagent_coordinator.RoleDispatch],
        harness: subagent_coordinator.HarnessAdapter,
    ) -> Sequence[subagent_coordinator.RoleRoundResult]:
        """Dispatches all roles in an execution wave through the harness and awaits results."""
        prov = get_singleton(provision.WorkspaceProvisioner)
        handles: List[str] = []
        for dispatch in wave:
            try:
                prov.lock_workspace_directories(
                    dispatch.workspace_dir,
                    role_name=dispatch.role_name,
                    dir_scope=dispatch.dir_scope,
                )
            except Exception:
                pass
            handle = harness.dispatch_role(dispatch)
            handles.append(handle)

        results: List[subagent_coordinator.RoleRoundResult] = []
        for handle in handles:
            res = harness.await_role(handle)
            results.append(res)

        for dispatch in wave:
            try:
                prov.unlock_workspace_directories(dispatch.workspace_dir)
            except Exception:
                pass

        return tuple(results)

    # Contract: reset preexisting role workspaces for declared roles upon initiating orchestration
    # Contract: iterate through execution waves until all units in scope evaluate clean, role fails, or max_waves reached
    # Contract: periodically poll active workers through harness.poll_role or harness.await_role at configurable interval (default 10s)
    # Contract: when role round reports status failed, stop execution and return non-converged summary with failure details
    # Contract: when consecutive unproductive rounds exceed threshold (default 2), stop execution and return non-converged summary
    # Contract: emit real-time progress notifications detailing role dispatch, round outcomes, token consumption, and work queue state
    # Contract: when all units evaluate clean across all roles, automatically delete all provisioned role workspaces in scope and return converged summary
    # Contract: aggregate cumulative token usage and monetary expenditure in orchestration summary
    def orchestrate(
        self,
        dir_scope: str,
        harness: subagent_coordinator.HarnessAdapter,
        target_role: Optional[str] = None,
        max_waves: int = 100,
        batch_size: Optional[int] = None,
        repo_root: Optional[str] = None,
        model_name: Optional[str] = None,
        poll_interval: Optional[float] = None,
        max_unproductive_turns: Optional[int] = None,
        target_node: Optional[str] = None,
        max_unproductive_rounds: Optional[int] = None,
        concurrent_subagents: Optional[int] = None,
    ) -> subagent_coordinator.OrchestrationSummary:
        """Orchestrates iterative multi-agent execution until DAG convergence or failure."""
        reg = get_singleton(role_registry.WorkspaceRegistry)
        work_mgr = get_singleton(work.WorkspaceWorkManager)
        root = repo_root or reg.discover_repository_root()

        # Resolve model parameters from model_configs.toml
        resolved_batch, _, resolved_unproductive, resolved_concurrent = (
            _resolve_model_parameters(root, model_name=model_name)
        )
        effective_batch_size = batch_size if batch_size is not None else resolved_batch
        effective_concurrent = (
            concurrent_subagents
            if concurrent_subagents is not None
            else resolved_concurrent
        )
        if effective_concurrent is not None:
            if effective_concurrent != 1:
                raise ValueError(
                    f"Invalid concurrent_subagents={effective_concurrent}; only 1 is supported."
                )
            harness_platform = getattr(harness, "platform_name", "") or getattr(
                harness, "name", ""
            )
            if not harness_platform and hasattr(harness, "__class__"):
                harness_platform = harness.__class__.__name__.lower()
            if "antigravity" in str(harness_platform).lower():
                raise ValueError(
                    "concurrent_subagents cannot be set for antigravity models."
                )

        user_unproductive = (
            max_unproductive_rounds
            if max_unproductive_rounds is not None
            else max_unproductive_turns
        )
        effective_max_unproductive = (
            user_unproductive
            if user_unproductive is not None
            else (resolved_unproductive if resolved_unproductive is not None else 5)
        )
        unproductive_rounds: Dict[str, int] = {}
        unresolved_reminders: Dict[str, str] = {}
        consecutive_identical_blames: Dict[str, int] = {}
        last_blame_fingerprints: Dict[str, Tuple[Tuple[str, ...], str]] = {}
        subagent_restarts: Dict[str, int] = {}
        consecutive_rejections: Dict[Tuple[str, str, str], int] = {}
        last_dispatched_time: Dict[str, float] = {}

        print(
            f"[ORCHESTRATE] Starting orchestration: scope='{dir_scope}', max_waves={max_waves}",
            flush=True,
        )

        # Reset and recommission role workspaces for declared roles in scope to ensure clean initial state with model binding
        all_scope_roles = reg.list_roles(repo_root=root, dir_scope=dir_scope)
        if target_role:
            target_clean = target_role.strip().lower()
            matching_idx = None
            for idx, r_entry in enumerate(all_scope_roles):
                r_name = (
                    r_entry.role_name if hasattr(r_entry, "role_name") else str(r_entry)
                )
                if r_name.lower() == target_clean:
                    matching_idx = idx
                    break
            if matching_idx is not None:
                all_scope_roles = list(all_scope_roles[: matching_idx + 1])
            else:
                try:
                    fused_r_def = reg.resolve_role_definition(
                        target_role, repo_root=root, dir_scope=dir_scope
                    )
                    if fused_r_def and fused_r_def.fused_roles:
                        all_scope_roles = [fused_r_def]
                except Exception:
                    pass

        for r_entry in all_scope_roles:
            r_name = (
                r_entry.role_name if hasattr(r_entry, "role_name") else str(r_entry)
            )
            ctypes: List[Optional[str]] = (
                ["interface", "implementation"]
                if getattr(r_entry, "split_component_workspaces", False)
                else [None]
            )
            for ctype in ctypes:
                ws_dir = reg.compute_workspace_dir(
                    r_name, dir_scope=dir_scope, repo_root=root, component_type=ctype
                )
                if os.path.isdir(ws_dir):
                    _archive_workspace_logs(ws_dir, dir_scope, r_name, root)
                    _delete_dir_robust(ws_dir)

        # Filter roles up to target_role if specified
        roles_to_evaluate: List[str] = []
        for r_entry in all_scope_roles:
            r_name = (
                r_entry.role_name if hasattr(r_entry, "role_name") else str(r_entry)
            )
            if getattr(r_entry, "split_component_workspaces", False):
                roles_to_evaluate.append(f"{r_name}:interface")
                roles_to_evaluate.append(f"{r_name}:implementation")
            else:
                roles_to_evaluate.append(r_name)

        wave_count = 0
        submitted_count = 0
        blamed_count = 0
        cumulative_input = 0
        cumulative_cached = 0
        cumulative_output = 0
        cumulative_cost = 0.0
        failure_msg: Optional[str] = None
        active_workers: Dict[str, str] = {}  # role_name -> task_handle
        assigned_targets_map: Dict[
            str, Sequence[str]
        ] = {}  # role_name -> assigned targets
        worker_idle_cycles: Dict[
            str, int
        ] = {}  # role_name -> count of consecutive idle poll intervals
        worker_start_times: Dict[str, float] = {}  # role_name -> timestamp of dispatch

        def _notify_state(converged: bool = False, failed: bool = False) -> None:
            update_fn = getattr(harness, "update_orchestration_state", None)
            if callable(update_fn):
                try:
                    update_fn(
                        dir_scope=dir_scope,
                        wave_count=wave_count,
                        active_workers=dict(active_workers),
                        assigned_targets=dict(assigned_targets_map),
                        all_scope_roles=list(roles_to_evaluate),
                        converged=converged,
                        failed=failed,
                    )
                except Exception:
                    pass

        try:
            _notify_state()

            # Continuous dynamic queue-driven process supervision loop
            sleep_interval = poll_interval if poll_interval is not None else 10.0

            while wave_count < max_waves:
                # 1. Harvest finished workers (non-blocking)
                worker_finished = False
                for role_name, handle in list(active_workers.items()):
                    if hasattr(harness, "poll_role"):
                        res = harness.poll_role(handle)
                    else:
                        res = harness.await_role(handle)
                    if res is not None:
                        del active_workers[role_name]
                        assigned_for_role = assigned_targets_map.pop(role_name, ())
                        worker_idle_cycles.pop(role_name, None)
                        worker_start_times.pop(role_name, None)
                        worker_finished = True
                        submitted_count += len(res.submitted_targets)
                        blamed_count += len(res.blamed_targets)
                        if res.telemetry:
                            cumulative_input += res.telemetry.input_tokens
                            cumulative_cached += res.telemetry.cached_tokens
                            cumulative_output += res.telemetry.output_tokens
                            cumulative_cost += res.telemetry.cost_usd
                        tok_info = (
                            f", tokens={res.telemetry.total_tokens} (${res.telemetry.cost_usd:.4f})"
                            if res.telemetry
                            else ""
                        )
                        print(
                            f"[ORCHESTRATE] Worker '{role_name}' finished [{res.status}]: "
                            f"submitted={len(res.submitted_targets)}, blamed={len(res.blamed_targets)}{tok_info}, "
                            f"elapsed={res.wall_clock_seconds:.1f}s",
                            flush=True,
                        )
                        try:
                            ws_finish = reg.compute_workspace_dir(
                                role_name, dir_scope=dir_scope, repo_root=root
                            )
                            prov_finish = get_singleton(provision.WorkspaceProvisioner)
                            prov_finish.unlock_workspace_directories(ws_finish)
                        except Exception:
                            pass
                        if res.status == "failed":
                            try:
                                harness.interrupt_role(handle)
                            except Exception:
                                pass
                            failure_msg = (
                                res.failure_reason
                                or f"Role {role_name} failed execution."
                            )
                            break

                        base_role, ctype = _split_role_key(role_name)
                        r_def = None
                        try:
                            r_def = reg.resolve_role_definition(
                                base_role, repo_root=root
                            )
                        except Exception:
                            pass

                        is_auditor = False
                        if r_def:
                            is_auditor = bool(
                                r_def.audit_tag
                                or not r_def.src_pattern
                                or not r_def.writable_file_patterns
                            )

                        if r_def and r_def.fused_roles and res.status != "failed":
                            ws_dir = reg.compute_workspace_dir(
                                base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
                            )
                            try:
                                from autofab.support.lib import (
                                    autofab_role_tool as role_tool,
                                )
                            except ImportError:
                                from autofab.support.lib import (
                                    autofab_role_tool as role_tool,
                                )
                            v_code = role_tool.run_verify_fused_cli([ws_dir])
                            if v_code != 0:
                                retry_key = f"fused_retry_{role_name}"
                                retries = unproductive_rounds.get(retry_key, 0) + 1
                                unproductive_rounds[retry_key] = retries
                                if retries > 3:
                                    failure_msg = f"Fused worker for role '{role_name}' failed verification and exceeded max 3 retries."
                                    break
                                unresolved_reminders[role_name] = (
                                    f"Fused verification failed (attempt {retries}/3). "
                                    f"Please run your workspace verification micro-binaries (bin/verify_*) to diagnose and fix errors."
                                )
                                queue_dirty = True
                                continue
                            else:
                                unproductive_rounds.pop(
                                    f"fused_retry_{role_name}", None
                                )
                                role_tool.run_harvest_fused_cli([ws_dir])
                                submitted_count += len(assigned_for_role) or 1

                        if (
                            len(res.submitted_targets) == 0
                            and len(res.blamed_targets) == 0
                        ):
                            # Verify whether assigned targets transitioned to clean or were resolved in active work queue
                            ready_now, _ = work_mgr.compute_role_work_queue(
                                base_role,
                                dir_scope=dir_scope,
                                repo_root=root,
                                target_unit=target_node,
                            )
                            if ctype:
                                ready_now = [
                                    it
                                    for it in ready_now
                                    if _target_component_type(it.target_file) == ctype
                                ]
                            ready_targets_now = {item.target_file for item in ready_now}
                            is_resolved = False
                            if assigned_for_role:
                                is_resolved = any(
                                    t not in ready_targets_now
                                    for t in assigned_for_role
                                )
                            elif not ready_now:
                                is_resolved = True

                            if is_resolved:
                                unproductive_rounds[role_name] = 0
                                unresolved_reminders.pop(role_name, None)
                            else:
                                unproductive_rounds[role_name] = (
                                    unproductive_rounds.get(role_name, 0) + 1
                                )
                                unresolved_reminders[role_name] = (
                                    f"CRITICAL REMINDER: The previous round for role '{role_name}' concluded without submitting, blaming, or failing any assigned targets.\n"
                                    f"While ready targets remain unresolved, conversational commentary without tool execution is strictly prohibited.\n"
                                    f"You must verify your work with `bin/check_files <target>` and immediately resolve targets by running:\n"
                                    f'  - `bin/submit <target> "<summary>"` (to certify valid targets),\n'
                                    f'  - `bin/blame <culprit_target> "<critique>"` (if an upstream dependency has defects), or\n'
                                    f"  - `bin/fail` (if encountering an unrecoverable failure).\n"
                                    f"Once all ready targets are resolved, or when `bin/get_work` gives no further work to do, conclude your round immediately with summary text and NO tool calls."
                                )
                                if (
                                    unproductive_rounds[role_name]
                                    >= effective_max_unproductive
                                ):
                                    failure_msg = (
                                        f"Role '{role_name}' made no progress (0 submitted, 0 blamed) "
                                        f"for {unproductive_rounds[role_name]} consecutive rounds."
                                    )
                                    print(
                                        f"[ORCHESTRATE] Circuit breaker tripped: {failure_msg}",
                                        flush=True,
                                    )
                                    break
                        else:
                            unproductive_rounds[role_name] = 0
                            unresolved_reminders.pop(role_name, None)

                        if (
                            len(res.submitted_targets) > 0
                            and len(res.blamed_targets) == 0
                        ):
                            consecutive_identical_blames[role_name] = 0
                            last_blame_fingerprints.pop(role_name, None)
                            subagent_restarts[role_name] = 0

                        if len(res.submitted_targets) > 0:
                            # When an author submits modified targets, clear consecutive blames
                            # for any other roles that had blamed those targets, as the code under test has been modified.
                            sub_set = {
                                os.path.normpath(t).replace("\\", "/")
                                for t in res.submitted_targets
                            }
                            for other_role, fp in list(last_blame_fingerprints.items()):
                                if other_role != role_name:
                                    blamed_set = {
                                        os.path.normpath(t).replace("\\", "/")
                                        for t in fp[0]
                                    }
                                    if blamed_set & sub_set or any(
                                        any(
                                            bt.endswith(st) or st.endswith(bt)
                                            for st in sub_set
                                        )
                                        for bt in blamed_set
                                    ):
                                        consecutive_identical_blames[other_role] = 0
                                        last_blame_fingerprints.pop(other_role, None)

                            for (w_r, a_r, t_r) in list(consecutive_rejections.keys()):
                                if (w_r == role_name or a_r == role_name) and (
                                    t_r in sub_set
                                    or any(
                                        t_r.endswith(st) or st.endswith(t_r)
                                        for st in sub_set
                                    )
                                ):
                                    consecutive_rejections.pop((w_r, a_r, t_r), None)

                        # Harvest and evaluate any rejections delivered by this worker
                        rejections: List[Dict[str, Any]] = []
                        ws_dir_rej = reg.compute_workspace_dir(
                            base_role,
                            dir_scope=dir_scope,
                            repo_root=root,
                            component_type=ctype,
                        )
                        for r_buf_dir in (ws_dir_rej, root):
                            r_buf_p = os.path.join(
                                r_buf_dir, ".autofab_reject_buffer.json"
                            )
                            if os.path.isfile(r_buf_p):
                                try:
                                    with open(r_buf_p, "r", encoding="utf-8") as f:
                                        r_data = json.load(f)
                                        if isinstance(r_data, list):
                                            rejections.extend(r_data)
                                    os.remove(r_buf_p)
                                except Exception:
                                    pass

                        for rej in rejections:
                            rej_worker = (
                                _split_role_key(rej.get("worker") or role_name)[0]
                            ).split(":")[-1].strip().lower()
                            rej_auditor = (
                                rej.get("auditor") or ""
                            ).split(":")[-1].strip().lower()
                            rej_target = os.path.normpath(
                                rej.get("target") or rej.get("file_path") or ""
                            ).replace("\\", "/")
                            if not rej_auditor:
                                try:
                                    for r_cand in all_scope_roles:
                                        r_cand_name = (
                                            r_cand.role_name
                                            if hasattr(r_cand, "role_name")
                                            else str(r_cand)
                                        ).split(":")[-1].strip().lower()
                                        r_cand_def = reg.resolve_role_definition(
                                            r_cand_name, repo_root=root
                                        )
                                        if r_cand_def and (
                                            r_cand_def.audit_tag
                                            or not r_cand_def.src_pattern
                                            or not r_cand_def.writable_file_patterns
                                        ):
                                            if rej_worker in (
                                                r_cand_def.role_deps or ()
                                            ) or rej_worker in (
                                                r_cand_def.feedback_role_deps or ()
                                            ):
                                                rej_auditor = r_cand_name
                                                break
                                except Exception:
                                    pass
                            if rej_worker and rej_auditor and rej_target:
                                rej_key = (rej_worker, rej_auditor, rej_target)
                                consecutive_rejections[rej_key] = (
                                    consecutive_rejections.get(rej_key, 0) + 1
                                )
                                if consecutive_rejections[rej_key] >= 2:
                                    print(
                                        f"[ORCHESTRATE] Circuit breaker: 2 consecutive rejections between auditor '{rej_auditor}' and worker '{rej_worker}' on '{rej_target}'. "
                                        f"Restarting both roles with clean workspaces and sessions...",
                                        flush=True,
                                    )
                                    for reset_role in (rej_worker, rej_auditor):
                                        h_act = active_workers.pop(reset_role, None)
                                        if h_act:
                                            try:
                                                harness.interrupt_role(h_act)
                                            except Exception:
                                                pass
                                        target_ws = reg.compute_workspace_dir(
                                            reset_role,
                                            dir_scope=dir_scope,
                                            repo_root=root,
                                        )
                                        if os.path.isdir(target_ws):
                                            _archive_workspace_logs(
                                                target_ws, dir_scope, reset_role, root
                                            )
                                            _delete_dir_robust(target_ws)
                                        try:
                                            prov = get_singleton(
                                                provision.WorkspaceProvisioner
                                            )
                                            prov.commission(
                                                reset_role,
                                                dir_scope=dir_scope,
                                                repo_root=root,
                                                model=model_name,
                                            )
                                            if effective_batch_size is not None:
                                                _persist_batch_size(
                                                    target_ws, effective_batch_size
                                                )
                                        except Exception:
                                            pass
                                        advisory = (
                                            f"[CIRCUIT BREAKER ADVISORY] Your workspace and conversation session were restarted "
                                            f"with a clean slate because 2 consecutive rejections occurred between auditor '{rej_auditor}' "
                                            f"and worker '{rej_worker}' on '{rej_target}'. Please re-evaluate the specification "
                                            f"and contracts from first principles to resolve the impasse."
                                        )
                                        unresolved_reminders[reset_role] = advisory
                                    consecutive_rejections[rej_key] = 0

                        if len(res.blamed_targets) > 0:
                            ws_dir = reg.compute_workspace_dir(
                                role_name, dir_scope=dir_scope, repo_root=root
                            )
                            blame_fp = _extract_blame_fingerprint(
                                ws_dir, res.blamed_targets, repo_root=root
                            )
                            candidate_buffers = (
                                app_info.get_blame_buffer_filenames()
                                if hasattr(app_info, "get_blame_buffer_filenames")
                                else ()
                            )
                            if not candidate_buffers:
                                candidate_buffers = (
                                    getattr(
                                        app_info,
                                        "DEFAULT_BLAME_BUFFER_FILE",
                                        ".autofab_blame_buffer.json",
                                    ),
                                )
                            for bname in candidate_buffers:
                                bp = os.path.join(ws_dir, bname)
                                if os.path.isfile(bp):
                                    try:
                                        os.remove(bp)
                                    except OSError:
                                        pass

                            prev_fp = last_blame_fingerprints.get(role_name)
                            if prev_fp is not None and prev_fp == blame_fp:
                                consecutive_identical_blames[role_name] = (
                                    consecutive_identical_blames.get(role_name, 0) + 1
                                )
                            else:
                                last_blame_fingerprints[role_name] = blame_fp
                                consecutive_identical_blames[role_name] = 1

                            if consecutive_identical_blames[role_name] >= 2:
                                restarts = subagent_restarts.get(role_name, 0) + 1
                                subagent_restarts[role_name] = restarts
                                if restarts >= 10:
                                    failure_msg = (
                                        f"Role '{role_name}' delivered identical blame repeatedly and exceeded max 10 restarts "
                                        f"(blamed targets: {list(res.blamed_targets)})."
                                    )
                                    print(
                                        f"[ORCHESTRATE] Circuit breaker tripped: {failure_msg}",
                                        flush=True,
                                    )
                                    break
                                else:
                                    print(
                                        f"[ORCHESTRATE] Circuit breaker: Subagent '{role_name}' delivered identical blame twice in a row. "
                                        f"Restarting subagent with clean workspace and session (restart {restarts}/10)...",
                                        flush=True,
                                    )
                                    try:
                                        harness.interrupt_role(handle)
                                    except Exception:
                                        pass
                                    if os.path.isdir(ws_dir):
                                        _archive_workspace_logs(
                                            ws_dir, dir_scope, role_name, root
                                        )
                                        _delete_dir_robust(ws_dir)
                                    prov = get_singleton(provision.WorkspaceProvisioner)
                                    prov.commission(
                                        role_name,
                                        dir_scope=dir_scope,
                                        repo_root=root,
                                        model=model_name,
                                    )
                                    if effective_batch_size is not None:
                                        _persist_batch_size(
                                            ws_dir, effective_batch_size
                                        )
                                    consecutive_identical_blames[role_name] = 0
                                    fp_str = str(blame_fp)
                                    if len(fp_str) > 300:
                                        fp_str = fp_str[:297] + "..."
                                    advisory = (
                                        f"[CIRCUIT BREAKER ADVISORY] Your previous session in workspace '{ws_dir}' was terminated "
                                        f"and restarted with a clean workspace (restart {restarts}/10) because it delivered consecutive "
                                        f"identical blame signatures without making progress (blamed targets: {sorted(res.blamed_targets)}; "
                                        f"signature: {fp_str}). Please review your strategy carefully, verify all preconditions, and adopt a fresh approach."
                                    )
                                    unresolved_reminders[role_name] = advisory

                if worker_finished:
                    _notify_state()

                if failure_msg is not None:
                    _notify_state(failed=True)
                    for h in active_workers.values():
                        harness.interrupt_role(h)
                    break

                # 1b. Check active workers for idling after resolving all assigned targets
                try:
                    pending_mgr = get_singleton(pending.WorkspacePendingManager)
                except Exception:
                    pending_mgr = None

                for role_name, handle in list(active_workers.items()):
                    base_role, ctype = _split_role_key(role_name)
                    ws_dir = reg.compute_workspace_dir(
                        base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
                    )
                    pending_work = (
                        pending_mgr.get_pending_work(ws_dir) if pending_mgr else []
                    )
                    assigned_for_role = assigned_targets_map.get(role_name, ())
                    ready_for_role, _ = work_mgr.compute_role_work_queue(
                        base_role,
                        dir_scope=dir_scope,
                        repo_root=root,
                        target_unit=target_node,
                    )
                    if ctype:
                        ready_for_role = [
                            it
                            for it in ready_for_role
                            if _target_component_type(it.target_file) == ctype
                        ]
                    ready_targets_set = {item.target_file for item in ready_for_role}
                    has_unresolved_assigned = any(
                        t in ready_targets_set for t in assigned_for_role
                    )

                    # Enforce an initialization grace period before evaluating idle worker reaping
                    worker_age = time.time() - worker_start_times.get(role_name, 0.0)
                    grace_period = 15.0 if sleep_interval >= 0.1 else 0.0

                    if (
                        worker_age >= grace_period
                        and not pending_work
                        and not has_unresolved_assigned
                        and assigned_for_role
                    ):
                        idle_count = worker_idle_cycles.get(role_name, 0) + 1
                        worker_idle_cycles[role_name] = idle_count
                        if idle_count >= 2:
                            print(
                                f"[ORCHESTRATE] Reaping idle worker '{role_name}' after {idle_count} polling intervals with all assigned work resolved.",
                                flush=True,
                            )
                            try:
                                harness.interrupt_role(handle)
                            except Exception:
                                pass
                            if idle_count >= 4:
                                del active_workers[role_name]
                                assigned_targets_map.pop(role_name, None)
                                worker_idle_cycles.pop(role_name, None)
                                worker_start_times.pop(role_name, None)
                                worker_finished = True
                                _notify_state()
                    else:
                        worker_idle_cycles[role_name] = 0

                # 2. Check work queues dynamically on each polling cycle for asynchronous unblocked role dispatch
                all_clean = True
                blocked_count = 0
                candidate_ready_map: Dict[str, Sequence[str]] = {}

                for r_name in roles_to_evaluate:
                    base_role, ctype = _split_role_key(r_name)
                    ready, blocked = work_mgr.compute_role_work_queue(
                        base_role,
                        dir_scope=dir_scope,
                        repo_root=root,
                        target_unit=target_node,
                    )
                    if ctype:
                        ready = [
                            it
                            for it in ready
                            if _target_component_type(it.target_file) == ctype
                        ]
                        blocked = [
                            it
                            for it in blocked
                            if _target_component_type(it.target_file) == ctype
                        ]
                    if ready:
                        all_clean = False
                        if r_name not in active_workers:
                            candidate_ready_map[r_name] = [
                                item.target_file for item in ready
                            ]
                    if blocked:
                        all_clean = False
                        blocked_count += len(blocked)

                active_units_by_role = {
                    r: _collect_units_for_paths(assigned_targets_map.get(r, ()))
                    for r in active_workers
                }
                candidate_units_by_role = {
                    r: _collect_units_for_paths(t_paths)
                    for r, t_paths in candidate_ready_map.items()
                }

                ready_roles_map: Dict[str, Sequence[str]] = {}
                for r_name, target_paths in candidate_ready_map.items():
                    up_roles = _get_upstream_roles_for_role(r_name, reg, root)
                    unblocked_targets: List[str] = []
                    for t_path in target_paths:
                        t_keys = _extract_unit_keys(t_path)
                        is_withheld = any(
                            bool(t_keys & active_units_by_role.get(up_r, set()))
                            or bool(t_keys & candidate_units_by_role.get(up_r, set()))
                            for up_r in up_roles
                        )
                        if not is_withheld:
                            unblocked_targets.append(t_path)
                    if unblocked_targets:
                        ready_roles_map[r_name] = unblocked_targets

                # 3. Clean convergence check
                if not active_workers and all_clean:
                    retain_ws = (
                        os.environ.get("AUTOFAB_RETAIN_WORKSPACES") == "1"
                        or os.environ.get(f"{app_info.ENV_PREFIX}_RETAIN_WORKSPACES") == "1"
                    )
                    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    )
                    for r_name in roles_to_evaluate:
                        base_role, ctype = _split_role_key(r_name)
                        ws_dir = reg.compute_workspace_dir(
                            base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
                        )
                        if os.path.isdir(ws_dir):
                            if retain_ws:
                                try:
                                    status_file = os.path.join(ws_dir, "flight_status.json")
                                    with open(status_file, "w", encoding="utf-8") as sf:
                                        json.dump(
                                            {
                                                "status": "finished",
                                                "scope": dir_scope,
                                                "role": r_name,
                                                "outcome": "PASS",
                                                "finished_at": now_iso,
                                            },
                                            sf,
                                            indent=2,
                                        )
                                except Exception:
                                    pass
                            else:
                                _archive_workspace_logs(ws_dir, dir_scope, r_name, root)
                                _delete_dir_robust(ws_dir)

                    total_tokens = (
                        cumulative_input + cumulative_cached + cumulative_output
                    )
                    telemetry = subagent_coordinator.TokenUsage(
                        input_tokens=cumulative_input,
                        cached_tokens=cumulative_cached,
                        output_tokens=cumulative_output,
                        total_tokens=total_tokens,
                        cost_usd=cumulative_cost,
                    )
                    print(
                        f"[ORCHESTRATE] Clean convergence achieved across all roles in scope '{dir_scope}'!",
                        flush=True,
                    )
                    _notify_state(converged=True)
                    return subagent_coordinator.OrchestrationSummary(
                        is_converged=True,
                        total_waves=wave_count,
                        submitted_count=submitted_count,
                        blamed_count=blamed_count,
                        total_telemetry=telemetry,
                        status_message="All units converged cleanly across all roles.",
                    )

                # 4. Deadlock check: no active workers, no ready roles, but blocked units remain
                if not active_workers and not ready_roles_map:
                    total_tokens = (
                        cumulative_input + cumulative_cached + cumulative_output
                    )
                    telemetry = subagent_coordinator.TokenUsage(
                        input_tokens=cumulative_input,
                        cached_tokens=cumulative_cached,
                        output_tokens=cumulative_output,
                        total_tokens=total_tokens,
                        cost_usd=cumulative_cost,
                    )
                    print(
                        f"[ORCHESTRATE] Deadlocked: {blocked_count} units blocked on unresolved prerequisites.",
                        flush=True,
                    )
                    _notify_state(failed=True)
                    return subagent_coordinator.OrchestrationSummary(
                        is_converged=False,
                        total_waves=wave_count,
                        submitted_count=submitted_count,
                        blamed_count=blamed_count,
                        total_telemetry=telemetry,
                        status_message=f"Orchestration deadlocked: {blocked_count} units blocked on unresolved prerequisites.",
                    )

                # 5. Dispatch unblocked ready roles concurrently or sequentially
                dispatched_any = False
                if wave_count < max_waves:
                    if effective_concurrent == 1 and active_workers:
                        # With concurrent_subagents = 1, do not dispatch when a worker is already running
                        pass
                    else:
                        candidate_roles = [
                            r for r in ready_roles_map if r not in active_workers
                        ]
                        if effective_concurrent == 1 and candidate_roles:
                            candidate_roles.sort(
                                key=lambda r: last_dispatched_time.get(r, 0.0),
                                reverse=True,
                            )
                            candidate_roles = candidate_roles[:1]

                        for r_name in candidate_roles:
                            base_role, ctype = _split_role_key(r_name)
                            target_paths = ready_roles_map[r_name]
                            if (
                                effective_batch_size is not None
                                and effective_batch_size > 0
                            ):
                                target_paths = target_paths[:effective_batch_size]

                            ws_dir = reg.compute_workspace_dir(
                                base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
                            )
                            if not os.path.isdir(ws_dir) or not os.path.isdir(
                                os.path.join(ws_dir, "bin")
                            ):
                                prov = get_singleton(provision.WorkspaceProvisioner)
                                prov.commission(
                                    base_role,
                                    dir_scope=dir_scope,
                                    repo_root=root,
                                    model=model_name,
                                    component_type=ctype,
                                )
                            try:
                                sync_svc = get_singleton(sync.WorkspaceSynchronizer)
                                sync_svc.pull(
                                    ws_dir,
                                    root,
                                    base_role,
                                    dir_scope=dir_scope,
                                    silent=True,
                                )
                                sync_svc.refresh_system_files(
                                    ws_dir,
                                    root,
                                    base_role,
                                    dir_scope=dir_scope,
                                    silent=True,
                                )
                            except Exception:
                                pass

                            ws_scope = (
                                dir_scope.strip("/").split("/")[-1]
                                if dir_scope
                                else ""
                            )
                            ws_target_paths = target_paths
                            if dir_scope and ws_scope and dir_scope != ws_scope:
                                ws_target_paths = []
                                for tp in target_paths:
                                    if tp.startswith(dir_scope + "/"):
                                        ws_target_paths.append(
                                            ws_scope + "/" + tp[len(dir_scope) + 1 :]
                                        )
                                    elif tp.startswith("//" + dir_scope + "/"):
                                        ws_target_paths.append(
                                            "//"
                                            + ws_scope
                                            + "/"
                                            + tp[len("//" + dir_scope) + 1 :]
                                        )
                                    else:
                                        ws_target_paths.append(tp)

                            try:
                                work_mgr = get_singleton(work.WorkspaceWorkManager)
                                work_mgr.set_pending_work(ws_dir, ws_target_paths)
                            except Exception:
                                pass

                            if effective_batch_size is not None:
                                _persist_batch_size(ws_dir, effective_batch_size)

                            reminder = unresolved_reminders.pop(r_name, "")
                            dispatch = subagent_coordinator.RoleDispatch(
                                role_name=r_name,
                                workspace_dir=ws_dir,
                                dir_scope=ws_scope,
                                ready_targets=tuple(ws_target_paths),
                                batch_size=effective_batch_size,
                                task_prompt=reminder,
                            )
                            try:
                                prov = get_singleton(provision.WorkspaceProvisioner)
                                prov.lock_workspace_directories(
                                    ws_dir,
                                    role_name=r_name,
                                    dir_scope=dir_scope,
                                    repo_root=root,
                                )
                            except Exception:
                                pass

                            handle = harness.dispatch_role(dispatch)
                            active_workers[r_name] = handle
                            assigned_targets_map[r_name] = tuple(target_paths)
                            worker_idle_cycles[r_name] = 0
                            now_t = time.time()
                            worker_start_times[r_name] = now_t
                            last_dispatched_time[r_name] = now_t
                            dispatched_any = True
                            print(
                                f"[ORCHESTRATE] Dispatched role '{r_name}' on {len(target_paths)} target(s): {', '.join(target_paths)}",
                                flush=True,
                            )

                    if dispatched_any:
                        wave_count += 1
                        _notify_state()
                elif not active_workers:
                    # Max waves reached and all active workers have finished
                    break

                # 6. Sleep if active workers are still running
                if active_workers:
                    time.sleep(sleep_interval)
        except (KeyboardInterrupt, SystemExit):
            _notify_state(failed=True)
            print(
                f"[ORCHESTRATE] Interruption received; interrupting {len(active_workers)} active worker(s) and cleaning up workspaces...",
                flush=True,
            )
            for h in active_workers.values():
                try:
                    harness.interrupt_role(h)
                except Exception:
                    pass
            for r_name in roles_to_evaluate:
                base_role, ctype = _split_role_key(r_name)
                ws_dir = reg.compute_workspace_dir(
                    base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
                )
                if os.path.isdir(ws_dir):
                    _archive_workspace_logs(ws_dir, dir_scope, r_name, root)
                    _delete_dir_robust(ws_dir)
            raise

        if active_workers:
            for h in active_workers.values():
                try:
                    harness.interrupt_role(h)
                except Exception:
                    pass

        # Guarantee all role workspaces in scope are unlocked upon orchestrator exit
        for r_name in roles_to_evaluate:
            base_role, ctype = _split_role_key(r_name)
            ws_dir = reg.compute_workspace_dir(
                base_role, dir_scope=dir_scope, repo_root=root, component_type=ctype
            )
            if os.path.isdir(ws_dir):
                try:
                    prov = get_singleton(provision.WorkspaceProvisioner)
                    prov.unlock_workspace_directories(ws_dir)
                except Exception:
                    pass

        total_tokens = cumulative_input + cumulative_cached + cumulative_output
        telemetry = subagent_coordinator.TokenUsage(
            input_tokens=cumulative_input,
            cached_tokens=cumulative_cached,
            output_tokens=cumulative_output,
            total_tokens=total_tokens,
            cost_usd=cumulative_cost,
        )

        if failure_msg is not None:
            print(f"[ORCHESTRATE] Execution halted: {failure_msg}", flush=True)
            return subagent_coordinator.OrchestrationSummary(
                is_converged=False,
                total_waves=wave_count,
                submitted_count=submitted_count,
                blamed_count=blamed_count,
                total_telemetry=telemetry,
                status_message=f"Orchestration failed: {failure_msg}",
            )

        print(
            f"[ORCHESTRATE] Maximum wave limit ({max_waves}) reached before convergence.",
            flush=True,
        )
        return subagent_coordinator.OrchestrationSummary(
            is_converged=False,
            total_waves=wave_count,
            submitted_count=submitted_count,
            blamed_count=blamed_count,
            total_telemetry=telemetry,
            status_message=f"Maximum wave limit ({max_waves}) reached before convergence.",
        )

    # Contract: Resolves the canonical repository logs directory for a role workspace.
    def resolve_log_dir(self, workspace_dir: str) -> str:
        """Resolves the canonical repository logs directory for a role workspace."""
        return subagent_coordinator.resolve_log_dir(workspace_dir)

    def resolve_model_parameters(
        self,
        repo_root: str,
        model_name: Optional[str] = None,
    ) -> Tuple[Optional[int], Optional[int], Optional[int], Optional[int]]:
        """Dynamically resolves subagent batch sizes, token limits, and unproductive round thresholds."""
        return _resolve_model_parameters(repo_root, model_name=model_name)


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T19:55:00Z
# LAST_CHANGED: 2026-11-10T21:20:00Z
# CHANGE: Add concurrent_subagents resolution, validation, and MRU sequential dispatch
# COVERAGE_AUDIT: 2026-10-18T19:13:51Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__

"""Low-level implementation for antigravity_harness_impl."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import tomllib
from typing import Any, Dict, List, Optional, Tuple

from support.lib.lifecycle import auto_initialize, get_singleton, singleton
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.subagent.lib import subagent_coordinator, subagent_harness

try:
    from support.lib import app_info
except ImportError:
    import app_info  # type: ignore
from . import antigravity_harness


def _load_model_pricing_rates() -> Tuple[Dict[str, Tuple[float, float, float]], str]:
    """Loads (cached_per_m, input_per_m, output_per_m) rate cards from model_configs.toml."""
    candidates: List[str] = []
    env_cfg = os.environ.get("AUTOFAB_MODEL_CONFIG_FILE")
    if env_cfg:
        candidates.append(env_cfg)
    candidates.append(os.path.join(os.getcwd(), "model_configs.toml"))
    get_user_cfg = getattr(app_info, "get_user_model_config_file", None)
    if callable(get_user_cfg):
        user_cfg = str(get_user_cfg())
        if user_cfg:
            candidates.append(user_cfg)
    get_tmpl_cfg = getattr(app_info, "get_template_model_config_file", None)
    if callable(get_tmpl_cfg):
        tmpl_cfg = str(get_tmpl_cfg())
        if tmpl_cfg:
            candidates.append(tmpl_cfg)

    raw_data: Dict[str, Any] = {}
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                with open(path, "rb") as f:
                    loaded = tomllib.load(f)
                if isinstance(loaded, dict):
                    raw_data = loaded
                    break
            except (tomllib.TOMLDecodeError, OSError):
                continue

    rates: Dict[str, Tuple[float, float, float]] = {}
    default_profile = str(raw_data.get("default", "")).lower()
    raw_models = raw_data.get("models", {})
    if isinstance(raw_models, dict):
        for profile_key, entry in raw_models.items():
            if not isinstance(entry, dict):
                continue
            cached = float(entry.get("rate_cached_in", 0.0))
            uncached = float(entry.get("rate_uncached_in", 0.0))
            out = float(entry.get("rate_out", 0.0))
            rate_tuple = (cached, uncached, out)
            rates[str(profile_key).lower()] = rate_tuple
            model_id = str(entry.get("model", "")).lower()
            if model_id:
                rates[model_id] = rate_tuple
    return rates, default_profile


def _read_blame_buffer(workspace_dir: str) -> List[str]:
    """Reads blamed culprit target paths from the workspace blame buffer."""
    candidate_names = (app_info.DEFAULT_BLAME_BUFFER_FILE,)
    for cand in candidate_names:
        buf_path = os.path.join(workspace_dir, cand)
        if not os.path.isfile(buf_path):
            continue
        try:
            with open(buf_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                res: List[str] = []
                for item in data:
                    if isinstance(item, str):
                        res.append(item)
                    elif isinstance(item, dict):
                        t = (
                            item.get("culprit_target")
                            or item.get("target")
                            or item.get("file")
                        )
                        if t:
                            res.append(str(t))
                if res:
                    return res
            elif isinstance(data, dict):
                res_any = data.get("targets") or data.get("blamed_targets") or []
                if res_any:
                    return [str(x) for x in res_any]
        except (OSError, json.JSONDecodeError):
            pass
    return []


def _resolve_pricing_rates(
    model_name: Optional[str] = None,
) -> Tuple[float, float, float]:
    """Resolves (cached_per_m, input_per_m, output_per_m) for model name from model_configs.toml."""
    rates, default_profile = _load_model_pricing_rates()
    default_rates = rates.get(default_profile) or rates.get("gemini-flash") or (0.0, 0.0, 0.0)
    if not model_name:
        return default_rates
    lower = model_name.lower()
    if lower in rates:
        return rates[lower]
    if "lite" in lower and "gemini-flash-lite" in rates:
        return rates["gemini-flash-lite"]
    if "flash" in lower and "gemini-flash" in rates:
        return rates["gemini-flash"]
    if "hydrogen" in lower:
        return rates.get("gemini-hydrogen") or rates.get("gemini-flash") or default_rates
    if "pro" in lower and "gemini-pro" in rates:
        return rates["gemini-pro"]
    if "argon" in lower and "gemini-argon" in rates:
        return rates["gemini-argon"]
    if "carbon" in lower and "gemini-carbon" in rates:
        return rates["gemini-carbon"]
    return default_rates


# Contract: TranscriptTelemetryParser realizes JSONL transcript parsing and Gemini pricing calculation.
class TranscriptTelemetryParser(antigravity_harness.TranscriptTelemetryParser):
    """Realizes JSONL transcript parsing and Gemini pricing calculation."""

    # Contract: TranscriptTelemetryParser.parse_transcript_file - parses transcript log and calculates cost_usd using rate card.
    def parse_transcript_file(
        self,
        transcript_path: str,
        model_name: Optional[str] = None,
    ) -> antigravity_harness.TranscriptTokenMetrics:
        """Parses a transcript log file and returns token metrics."""
        if not os.path.isfile(transcript_path):
            return antigravity_harness.TranscriptTokenMetrics(
                model_name=model_name or "gemini-flash"
            )

        input_tokens = 0
        cached_tokens = 0
        output_tokens = 0
        resolved_model = model_name or ""

        try:
            with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line_s = line.strip()
                    if not line_s:
                        continue
                    try:
                        data = json.loads(line_s)
                        if isinstance(data, dict):
                            # Inspect usage or metadata objects
                            usage = (
                                data.get("usage")
                                or data.get("metadata", {}).get("usage")
                                or {}
                            )
                            if isinstance(usage, dict):
                                in_t = (
                                    usage.get("input_tokens")
                                    or usage.get("prompt_tokens")
                                    or 0
                                )
                                cache_t = (
                                    usage.get("cached_tokens")
                                    or usage.get("cache_read_tokens")
                                    or 0
                                )
                                out_t = (
                                    usage.get("output_tokens")
                                    or usage.get("completion_tokens")
                                    or 0
                                )
                                input_tokens += int(in_t)
                                cached_tokens += int(cache_t)
                                output_tokens += int(out_t)

                            m_name = data.get("model") or data.get("metadata", {}).get(
                                "model"
                            )
                            if m_name and not resolved_model:
                                resolved_model = str(m_name)
                    except json.JSONDecodeError:
                        for m in re.finditer(
                            r"(?:input_tokens|Input tokens)[:=]\s*(\d+)",
                            line_s,
                            re.IGNORECASE,
                        ):
                            input_tokens += int(m.group(1))
                        for m in re.finditer(
                            r"(?:cached_tokens|Cached tokens)[:=]\s*(\d+)",
                            line_s,
                            re.IGNORECASE,
                        ):
                            cached_tokens += int(m.group(1))
                        for m in re.finditer(
                            r"(?:output_tokens|Output tokens)[:=]\s*(\d+)",
                            line_s,
                            re.IGNORECASE,
                        ):
                            output_tokens += int(m.group(1))
        except OSError:
            pass

        if not resolved_model:
            resolved_model = model_name or "gemini-flash"

        # Contract: Calculate cost_usd using rate card for resolved model.
        cached_per_m, input_per_m, output_per_m = _resolve_pricing_rates(resolved_model)
        cost_usd = (
            (input_tokens * (input_per_m / 1_000_000.0))
            + (cached_tokens * (cached_per_m / 1_000_000.0))
            + (output_tokens * (output_per_m / 1_000_000.0))
        )

        total_tokens = input_tokens + cached_tokens + output_tokens
        return antigravity_harness.TranscriptTokenMetrics(
            input_tokens=input_tokens,
            cached_tokens=cached_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
            model_name=resolved_model,
        )


# Contract: AntigravityHarnessAdapter realizes subagent execution in Antigravity role workspaces.
class AntigravityHarnessAdapter(antigravity_harness.AntigravityHarnessAdapter):
    """Realizes subagent execution in Antigravity role workspaces."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        custom_cmd: Optional[str] = None,
        transcript_parser: Optional[TranscriptTelemetryParser] = None,
    ) -> None:
        self.model_name = model_name or "gemini-flash"
        self.timeout_seconds = timeout_seconds
        self.custom_cmd = custom_cmd
        self.transcript_parser = transcript_parser or TranscriptTelemetryParser()
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._handle_counter = 0

    # Contract: AntigravityHarnessAdapter.dispatch_role - initiates subagent turn in designated workspace and returns task handle.
    def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
        """Dispatches work directive to an Antigravity role workspace."""
        try:
            from autofab.parts.workspace.lib import provision
            prov = get_singleton(provision.WorkspaceProvisioner)
            prov.lock_workspace_directories(
                dispatch.workspace_dir,
                role_name=dispatch.role_name,
                dir_scope=dispatch.dir_scope,
            )
        except Exception:
            pass

        self._handle_counter += 1
        handle = f"antigravity-task-{self._handle_counter}-{dispatch.role_name}"

        prompt_dir = app_info.resolve_state_dir(dispatch.workspace_dir)
        prompt_file = os.path.join(prompt_dir, "task_prompt.md")
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write(dispatch.task_prompt)

        cmd_template = (
            self.custom_cmd or "agy run --cwd {workspace_dir} --file {prompt_file}"
        )
        formatted_cmd = cmd_template.format(
            workspace_dir=dispatch.workspace_dir,
            prompt_file=prompt_file,
            role_name=dispatch.role_name,
            dir_scope=dispatch.dir_scope,
        )

        proc = None
        if formatted_cmd.strip() != "simulation":
            try:
                proc = subprocess.Popen(
                    formatted_cmd,
                    shell=True,
                    cwd=dispatch.workspace_dir,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            except OSError:
                proc = None

        self._tasks[handle] = {
            "dispatch": dispatch,
            "proc": proc,
            "cmd": formatted_cmd,
            "start_time": time.time(),
            "prompt_file": prompt_file,
        }
        return handle

    # Contract: AntigravityHarnessAdapter.poll_role - polls subagent turn execution non-blockingly without waiting for completion.
    def poll_role(
        self, task_handle: str
    ) -> Optional[subagent_coordinator.RoleTurnResult]:
        """Polls subagent turn execution non-blockingly without waiting for completion."""
        task = self._tasks.get(task_handle)
        if not task:
            return subagent_coordinator.RoleTurnResult(
                role="",
                status="failed",
                failure_reason=f"Unknown task handle: {task_handle}",
            )

        proc: Optional[subprocess.Popen[str]] = task.get("proc")
        if proc is None:
            return self.await_role(task_handle)

        retcode = proc.poll()
        if retcode is None:
            if self.timeout_seconds is not None:
                start_time: float = task.get("start_time", time.time())
                elapsed = time.time() - start_time
                if elapsed > self.timeout_seconds:
                    try:
                        proc.kill()
                        proc.wait()
                    except OSError:
                        pass
                    return self.await_role(task_handle)
            return None

        return self.await_role(task_handle)

    # Contract: AntigravityHarnessAdapter.await_role - awaits process completion, parses transcript telemetry, and returns RoleTurnResult.
    def await_role(self, task_handle: str) -> subagent_coordinator.RoleTurnResult:
        """Awaits subagent turn completion and returns outcome result."""
        task = self._tasks.get(task_handle)
        if not task:
            return subagent_coordinator.RoleTurnResult(
                role="",
                status="failed",
                failure_reason=f"Unknown task handle: {task_handle}",
            )

        dispatch: subagent_coordinator.RoleDispatch = task["dispatch"]
        proc: Optional[subprocess.Popen[str]] = task.get("proc")
        start_time: float = task.get("start_time", time.time())

        exit_code = 0
        stdout_txt = ""
        stderr_txt = ""

        if proc is not None:
            try:
                stdout_txt, stderr_txt = proc.communicate(timeout=self.timeout_seconds)
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                proc.kill()
                exit_code = -9
                stderr_txt = (
                    f"Execution timed out after {self.timeout_seconds} seconds."
                )

        elapsed = time.time() - start_time

        # Contract: Reads blamed culprit targets from workspace blame buffer.
        blamed = _read_blame_buffer(dispatch.workspace_dir)
        for cand in (app_info.DEFAULT_BLAME_BUFFER_FILE,):
            p = os.path.join(dispatch.workspace_dir, cand)
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

        submitted: List[str] = []
        for m in re.finditer(r"\[SUBMITTED\]\s*([a-zA-Z0-9_\-/\.]+)", stdout_txt):
            submitted.append(m.group(1))

        # Contract: Parse transcript telemetry from state directory.
        transcript_path = os.path.join(
            app_info.resolve_state_dir(dispatch.workspace_dir, create=False),
            "transcript.jsonl",
        )
        metrics = self.transcript_parser.parse_transcript_file(
            transcript_path, self.model_name
        )
        telemetry = subagent_coordinator.TokenUsage(
            input_tokens=metrics.input_tokens,
            cached_tokens=metrics.cached_tokens,
            output_tokens=metrics.output_tokens,
            total_tokens=metrics.total_tokens,
            cost_usd=metrics.cost_usd,
        )

        status = "complete"
        failure_reason = None
        fail_marker = os.path.join(
            app_info.resolve_state_dir(dispatch.workspace_dir, create=False),
            "failed_target.json",
        )
        if os.path.isfile(fail_marker):
            status = "failed"
            try:
                with open(fail_marker, "r", encoding="utf-8") as ff:
                    fdata = json.load(ff)
                    if isinstance(fdata, dict):
                        ftarget = str(fdata.get("target") or "").strip()
                        freason = str(fdata.get("reason") or "").strip()
                        failure_reason = (
                            f"Failed target '{ftarget}': {freason}"
                            if ftarget and freason
                            else (freason or "Target marked failed via bin/fail.")
                        )
            except Exception:
                failure_reason = "Target marked failed via bin/fail."
            try:
                os.remove(fail_marker)
            except OSError:
                pass
        elif exit_code != 0:
            status = "failed"
            failure_reason = (
                f"Process exited with non-zero code {exit_code}: {stderr_txt.strip()}"
            )
        elif blamed:
            status = "blamed"

        try:
            from autofab.parts.workspace.lib import provision
            prov = get_singleton(provision.WorkspaceProvisioner)
            prov.unlock_workspace_directories(dispatch.workspace_dir)
        except Exception:
            pass

        return subagent_coordinator.RoleTurnResult(
            role=dispatch.role_name,
            status=status,
            submitted_targets=submitted,
            blamed_targets=blamed,
            failure_reason=failure_reason,
            telemetry=telemetry,
            wall_clock_seconds=elapsed,
        )

    # Contract: AntigravityHarnessAdapter.interrupt_role - aborts active subagent task execution upon timeout or limit.
    def interrupt_role(self, task_handle: str) -> None:
        """Aborts active subagent task execution upon timeout or limit."""
        task = self._tasks.get(task_handle)
        if not task:
            return
        proc: Optional[subprocess.Popen[str]] = task.get("proc")
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass


# Contract: AntigravityHarnessManager realizes management of Antigravity execution adapters and transcript parsing in the agent session tier.
@singleton
class AntigravityHarnessManager(antigravity_harness.AntigravityHarnessManager):
    """Realizes management of Antigravity execution adapters and transcript parsing."""


    def __init__(self) -> None:
        self._parser = TranscriptTelemetryParser()

    # Contract: AntigravityHarnessManager.initialize - installs antigravity harness adapter factory into subagent harness registry.
    def initialize(self) -> None:
        """Initializes the manager and installs the adapter factory into the harness registry."""
        try:
            registry = get_singleton(subagent_harness.HarnessRegistry)
            registry.install_harness("antigravity", self.create_harness_adapter)
        except Exception:
            pass

    # Contract: AntigravityHarnessManager.create_harness_adapter - constructs and returns configured Antigravity harness adapter instance.
    def create_harness_adapter(
        self,
        model_name: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        max_context_tokens: Optional[int] = None,
        custom_cmd: Optional[str] = None,
        simulation_mode: bool = False,
        **kwargs: Any,
    ) -> antigravity_harness.AntigravityHarnessAdapter:
        """Constructs an Antigravity harness adapter instance."""
        cmd = custom_cmd
        if simulation_mode and not cmd:
            cmd = "simulation"
        return AntigravityHarnessAdapter(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            custom_cmd=cmd,
            transcript_parser=self._parser,
        )

    # Contract: AntigravityHarnessManager.get_transcript_parser - returns transcript telemetry parser instance.
    def get_transcript_parser(self) -> antigravity_harness.TranscriptTelemetryParser:
        """Returns the transcript telemetry parser service."""
        return self._parser


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-10-12T21:45:00Z
# CHANGE: author antigravity_harness_impl implementation library
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__

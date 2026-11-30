"""Low-level implementation for subagent_tool_impl."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Optional, Sequence

from support.lib.lifecycle import LifecycleResolutionError, auto_initialize, enter_phase, get_singleton, singleton
from support.lib import app_info
from autofab.parts.agent.lib import session as agent_session
from . import subagent_coordinator, subagent_harness, subagent_tool


# Contract: SubagentToolRunner realizes command dispatch and execution runner for subagent orchestration in the agent session tier.
@singleton
class SubagentToolRunner(subagent_tool.SubagentToolRunner):
    """Realizes command dispatch and execution runner for subagent orchestration."""


    # Contract: SubagentToolRunner.execute_command - parses CLI argument sequence and executes selected action.
    def execute_command(self, argv: Sequence[str]) -> int:
        """Dispatches and executes subagent commands matching an argument sequence."""
        parser = argparse.ArgumentParser(
            prog="orchestrate",
            description=f"{app_info.APP_TITLE} Multi-Agent Workspace Orchestrator",
        )
        subparsers = parser.add_subparsers(dest="command", metavar="<command>")

        orch_parser = subparsers.add_parser(
            "orchestrate",
            help="Orchestrates iterative multi-agent execution across topological waves.",
        )
        orch_parser.add_argument(
            "dir_scope",
            nargs="?",
            default="",
            help="Directory scope to orchestrate.",
        )
        orch_parser.add_argument(
            "target_role",
            nargs="?",
            default=None,
            help="Optional target role boundary to execute up to.",
        )
        orch_parser.add_argument(
            "--scope",
            dest="scope_opt",
            default="",
            help="Directory scope (alternative flag).",
        )
        orch_parser.add_argument(
            "--role",
            dest="role_opt",
            default=None,
            help="Target role boundary (alternative flag).",
        )
        orch_parser.add_argument(
            "--harness",
            default="antigravity",
            help="Subagent execution harness (antigravity, dsh, simulation).",
        )
        orch_parser.add_argument(
            "--model",
            default=None,
            help="Optional model name override.",
        )
        orch_parser.add_argument(
            "--max-waves",
            type=int,
            default=app_info.DEFAULT_MAX_WAVES,
            help=f"Maximum execution wave iterations (default: {app_info.DEFAULT_MAX_WAVES}).",
        )
        orch_parser.add_argument(
            "--batch-size",
            type=int,
            default=None,
            help="Maximum targets dispatched per role turn.",
        )
        orch_parser.add_argument(
            "--concurrent-subagents",
            type=int,
            default=None,
            help="Maximum concurrent running subagents (allowed value: 1).",
        )
        orch_parser.add_argument(
            "--timeout",
            type=float,
            default=None,
            help="Maximum execution timeout in seconds for subagent processes (default: no timeout).",
        )
        orch_parser.add_argument(
            "--max-context-tokens",
            type=int,
            default=None,
            help="Context token compaction limit for subagent processes.",
        )
        orch_parser.add_argument(
            "--max-unproductive-rounds",
            "--max-unproductive-turns",
            dest="max_unproductive_rounds",
            type=int,
            default=None,
            help="Maximum consecutive unproductive rounds before halting execution (default: resolved from model configuration or 5).",
        )
        orch_parser.add_argument(
            "--target",
            dest="target_node",
            default=None,
            help="Optional target unit or node boundary to restrict execution to.",
        )
        orch_parser.add_argument(
            "--repo-root",
            default=None,
            help="Repository root directory.",
        )
        orch_parser.add_argument(
            "--simulation",
            "--simulate",
            dest="simulation",
            action="store_true",
            help="Run in simulation mode without external subprocesses.",
        )
        orch_parser.add_argument(
            "--pretense",
            action="store_true",
            help="Use Pretense testing pipeline.",
        )
        orch_parser.add_argument(
            "--dsh-web",
            action="store_true",
            help="Use DeepSeek Harness Web loopback bridge.",
        )
        orch_parser.add_argument(
            "--experiment",
            dest="experiment",
            default=app_info.DEFAULT_EXPERIMENT,
            help=f"Active experiment identifier (default: {app_info.DEFAULT_EXPERIMENT}).",
        )
        orch_parser.add_argument(
            "--no-experiment",
            dest="no_experiment",
            action="store_true",
            help="Disable the default active experiment.",
        )

        args_list = list(argv)
        if not args_list or args_list[0] != "orchestrate":
            args_list = ["orchestrate"] + args_list

        parsed = parser.parse_args(args_list)
        if getattr(parsed, "no_experiment", False):
            parsed.experiment = None
        if parsed.command == "orchestrate":
            if getattr(parsed, "dsh_web", False) or app_info.resolve_default_dsh_web(parsed.repo_root):
                os.environ["AUTOFAB_DSH_WEB"] = "1"
            scope = parsed.scope_opt or parsed.dir_scope
            if not scope:
                parser.error("Directory scope must be specified.")
            target_role = parsed.role_opt or parsed.target_role
            return self.run_orchestrate(
                dir_scope=scope,
                target_role=target_role,
                harness="simulation" if parsed.simulation else parsed.harness,
                model=parsed.model,
                max_waves=parsed.max_waves,
                batch_size=parsed.batch_size,
                timeout=parsed.timeout,
                max_context_tokens=parsed.max_context_tokens,
                repo_root=parsed.repo_root,
                max_unproductive_rounds=parsed.max_unproductive_rounds,
                target_node=parsed.target_node,
                pretense=parsed.pretense,
                experiment=getattr(parsed, "experiment", None),
                concurrent_subagents=getattr(parsed, "concurrent_subagents", None),
            )

        parser.print_help()
        return 1

    # Contract: SubagentToolRunner.run_orchestrate - orchestrates multi-agent execution across topological waves until convergence.
    def run_orchestrate(
        self,
        dir_scope: str,
        target_role: Optional[str] = None,
        harness: Optional[str] = None,
        model: Optional[str] = None,
        max_waves: int = 100,
        batch_size: Optional[int] = None,
        timeout: Optional[float] = None,
        max_context_tokens: Optional[int] = None,
        repo_root: Optional[str] = None,
        max_unproductive_turns: Optional[int] = None,
        target_node: Optional[str] = None,
        max_unproductive_rounds: Optional[int] = None,
        pretense: bool = False,
        experiment: Optional[str] = None,
        concurrent_subagents: Optional[int] = None,
    ) -> int:
        """Orchestrates multi-agent execution across topological waves until convergence."""
        if experiment:
            os.environ["AUTOFAB_EXPERIMENT"] = experiment
            try:
                from support.lib import experiments

                experiments.set_active_experiments(experiment)
            except Exception:
                try:
                    from autofab.support.lib import experiments

                    experiments.set_active_experiments(experiment)
                except Exception:
                    pass
        effective_unproductive = (
            max_unproductive_rounds
            if max_unproductive_rounds is not None
            else max_unproductive_turns
        )
        resolver = get_singleton(subagent_harness.HarnessResolver)
        harness_name = harness or "antigravity"
        simulation_mode = harness_name.lower() == "simulation"
        adapter = resolver.resolve_harness(
            platform_name=harness_name,
            model_name=model,
            timeout_seconds=timeout,
            max_context_tokens=max_context_tokens,
            simulation_mode=simulation_mode,
        )

        coordinator = get_singleton(subagent_coordinator.SubagentCoordinator)
        summary = coordinator.orchestrate(
            dir_scope=dir_scope,
            harness=adapter,
            target_role=target_role,
            max_waves=max_waves,
            batch_size=batch_size,
            repo_root=repo_root,
            model_name=model,
            max_unproductive_rounds=effective_unproductive,
            target_node=target_node,
            concurrent_subagents=concurrent_subagents,
        )

        print(f"\n=== {app_info.APP_TITLE} Orchestration Summary ===")
        print(f"Status:     {'CONVERGED' if summary.is_converged else 'FAILED'}")
        print(f"Waves:      {summary.total_waves}")
        print(f"Submitted:  {summary.submitted_count}")
        print(f"Blamed:     {summary.blamed_count}")
        tel = summary.total_telemetry
        print(
            f"Tokens:     {tel.total_tokens} "
            f"(in: {tel.input_tokens}, cached: {tel.cached_tokens}, out: {tel.output_tokens})"
        )
        print(f"Message:    {summary.status_message}\n")

        return 0 if summary.is_converged else 1


# Contract: __orphan__ - CLI Entrypoint executing within agent_session lifecycle phase
def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI Entrypoint executing within agent_session lifecycle phase."""
    raw_args = list(argv) if argv is not None else sys.argv[1:]
    with enter_phase(agent_session.agent_session):
        try:
            runner = get_singleton(subagent_tool.SubagentToolRunner)
        except (KeyError, LifecycleResolutionError):
            from . import subagent_asm

            subagent_asm.__initialize__()
            runner = get_singleton(subagent_tool.SubagentToolRunner)
        return runner.execute_command(raw_args)


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-11-03T09:10:00Z
# CHANGE: Remove pretense2 pipeline option from orchestrate CLI arguments
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__

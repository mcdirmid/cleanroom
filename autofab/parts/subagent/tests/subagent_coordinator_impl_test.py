"""Unit tests for subagent_coordinator_impl."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
from typing import Any, Dict, List, Optional, Sequence, Tuple

from support.lib.lifecycle import LifecycleTestCase, enter_phase
from support.lib import app_info
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.subagent.lib import subagent_coordinator
from autofab.parts.subagent.lib.subagent_coordinator_impl import (
    SubagentCoordinator,
    __initialize__,
    resolve_model_parameters,
)
from autofab.parts.workspace_cli.lib import work
from autofab.parts.workspace.lib import (
    provision,
    role_registry,
    sync,
)


class FakeWorkspaceProvisioner:
    """Test double implementing WorkspaceProvisioner protocol."""

    tier = agent_session.agent_session

    def __init__(self) -> None:
        self.commissioned: List[Tuple[str, str]] = []

    def commission(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        reset: bool = False,
        model: Optional[str] = None,
        **kwargs: Any,
    ) -> role_registry.WorkspaceDescriptor:
        self.commissioned.append((role_name, dir_scope))
        ws_dir = custom_dest or f"/repo/autofab/.workspaces/{role_name}_{dir_scope}"
        r_def = role_registry.RoleDefinition(
            role_name=role_name,
            guide_path=f"guides/{role_name}.md",
            writable_file_patterns=[],
            readonly_file_patterns=[],
            feedback_role_deps=[],
        )
        return role_registry.WorkspaceDescriptor(
            workspace_dir=ws_dir,
            main_repository_root="/repo/autofab",
            role_definition=r_def,
            directory_scope=dir_scope,
        )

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


class FakeWorkspaceSynchronizer:
    """Test double implementing WorkspaceSynchronizer protocol."""

    tier = agent_session.agent_session

    def __init__(self) -> None:
        self.pulled: List[Tuple[str, str, str]] = []
        self.refreshed: List[Tuple[str, str, str]] = []

    def pull(
        self,
        workspace_dir: str,
        main_root: str,
        role_name: str,
        dir_scope: str = "",
        silent: bool = False,
        delete_missing: bool = True,
    ) -> int:
        self.pulled.append((workspace_dir, main_root, role_name))
        return 1

    def refresh_system_files(
        self,
        workspace_dir: str,
        main_root: str,
        role_name: str,
        dir_scope: str = "",
        silent: bool = False,
    ) -> int:
        self.refreshed.append((workspace_dir, main_root, role_name))
        return 1


class FakeWorkspaceRegistry:
    """Test double implementing WorkspaceRegistry protocol."""

    tier = agent_session.agent_session

    def __init__(
        self,
        roles: Sequence[role_registry.RoleDefinition],
        base_dir: Optional[str] = None,
    ) -> None:
        self.roles = list(roles)
        self.role_map = {r.role_name: r for r in self.roles}
        self.base_dir = base_dir

    def discover_repository_root(self, start_dir: Optional[str] = None) -> str:
        return self.base_dir or "/repo/autofab"

    def resolve_role_definition(
        self,
        role_name_or_address: str,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> role_registry.RoleDefinition:
        clean = role_name_or_address.split(":")[-1].strip().lower()
        if clean in self.role_map:
            return self.role_map[clean]
        raise KeyError(f"Role '{clean}' not found")

    def list_roles(
        self,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> Sequence[role_registry.RoleDefinition]:
        return list(self.roles)

    def compute_workspace_dir(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        component_type: Optional[str] = None,
    ) -> str:
        if custom_dest:
            return custom_dest
        folder = f"{role_name}_{component_type}_{dir_scope}" if component_type else f"{role_name}_{dir_scope}"
        if self.base_dir:
            return os.path.join(self.base_dir, folder)
        return f"/repo/autofab/.workspaces/{folder}"

    def record_workspace(
        self,
        descriptor: role_registry.WorkspaceDescriptor,
        repo_root: Optional[str] = None,
    ) -> None:
        pass

    def unregister_workspace(
        self, workspace_dir: str, repo_root: Optional[str] = None
    ) -> bool:
        return True

    def load_active_workspaces(
        self, repo_root: Optional[str] = None
    ) -> Sequence[role_registry.WorkspaceDescriptor]:
        return ()


class FakeWorkspaceWorkManager:
    """Test double implementing WorkspaceWorkManager protocol."""

    tier = agent_session.agent_session

    def __init__(
        self,
        queue_data: Optional[
            Dict[str, Tuple[Sequence[work.WorkQueueItem], Sequence[work.WorkQueueItem]]]
        ] = None,
    ) -> None:
        self.queue_data = queue_data or {}
        self.pending: Dict[str, List[str]] = {}

    def compute_role_work_queue(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: str,
        target_unit: Optional[str] = None,
    ) -> Tuple[Sequence[work.WorkQueueItem], Sequence[work.WorkQueueItem]]:
        self.last_target_unit = target_unit
        return self.queue_data.get(role_name, ((), ()))

    def get_pending_work(self, workspace_dir: str) -> Sequence[str]:
        return list(self.pending.get(workspace_dir, []))

    def set_pending_work(self, workspace_dir: str, targets: Sequence[str]) -> None:
        self.pending[workspace_dir] = list(targets)

    def clear_pending_work(self, workspace_dir: str) -> None:
        self.pending.pop(workspace_dir, None)

    def remove_pending_target(self, workspace_dir: str, target: str) -> bool:
        items = self.pending.get(workspace_dir, [])
        if target in items:
            items.remove(target)
            return True
        return False


class FakeHarnessAdapter:
    """Test double implementing HarnessAdapter protocol."""

    def __init__(
        self,
        scripted_results: Optional[
            Dict[str, subagent_coordinator.RoleRoundResult]
        ] = None,
    ) -> None:
        self.scripted_results = scripted_results or {}
        self.dispatches: List[subagent_coordinator.RoleDispatch] = []
        self.interrupted: List[str] = []
        self.state_updates: List[Dict[str, Any]] = []

    def update_orchestration_state(
        self,
        dir_scope: str,
        wave_count: int,
        active_workers: Any,
        assigned_targets: Any,
        all_scope_roles: Any,
        converged: bool = False,
        failed: bool = False,
    ) -> None:
        self.state_updates.append(
            {
                "dir_scope": dir_scope,
                "wave_count": wave_count,
                "active_workers": dict(active_workers),
                "assigned_targets": dict(assigned_targets),
                "all_scope_roles": list(all_scope_roles),
                "converged": converged,
                "failed": failed,
            }
        )

    def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
        self.dispatches.append(dispatch)
        return f"handle_{dispatch.role_name}"

    def await_role(self, task_handle: str) -> subagent_coordinator.RoleRoundResult:
        if task_handle in self.scripted_results:
            return self.scripted_results[task_handle]
        role = task_handle.replace("handle_", "")
        return subagent_coordinator.RoleRoundResult(
            role=role,
            status="clean",
            submitted_targets=("target.py",),
            telemetry=subagent_coordinator.TokenUsage(100, 50, 20, 170, 0.001),
        )

    def poll_role(
        self, task_handle: str
    ) -> Optional[subagent_coordinator.RoleRoundResult]:
        return self.await_role(task_handle)

    def interrupt_role(self, task_handle: str) -> None:
        self.interrupted.append(task_handle)


def _make_item(
    target_file: str, role_name: str, is_ready: bool = True
) -> work.WorkQueueItem:
    return work.WorkQueueItem(
        target_file=target_file,
        role_name=role_name,
        dirtiness_reasons=("modified",),
        dependency_files=(),
        is_ready=is_ready,
        blocked_reasons=() if is_ready else ("upstream dirty",),
        contract_files=(),
    )


class SubagentCoordinatorImplTest(LifecycleTestCase):
    """Test cases for SubagentCoordinator implementation."""

    def setUp(self) -> None:
        super().setUp()

        self.fake_provisioner = FakeWorkspaceProvisioner()
        self.registry.register_instance(
            self.fake_provisioner,
            keys=[provision.WorkspaceProvisioner],
            tier=agent_session.agent_session,
        )

        self.spec_role_high = role_registry.RoleDefinition(
            role_name="high",
            guide_path="guides/high.md",
            writable_file_patterns=["high/*.md"],
            readonly_file_patterns=[],
            feedback_role_deps=[],
            role_deps=[],
            star_role_deps=["high"],
            stub_role_deps=[],
            src_pattern="{unit_dir}/high/{unit_name}.md",
        )
        self.spec_role_low = role_registry.RoleDefinition(
            role_name="low",
            guide_path="guides/low.md",
            writable_file_patterns=["low/*.pyi"],
            readonly_file_patterns=["high/*.md"],
            feedback_role_deps=["high"],
            role_deps=["high"],
            star_role_deps=["low"],
            stub_role_deps=[],
            src_pattern="{unit_dir}/low/{unit_name}.pyi",
        )
        self.impl_role_lib = role_registry.RoleDefinition(
            role_name="lib",
            guide_path="guides/lib.md",
            writable_file_patterns=["lib/*.py"],
            readonly_file_patterns=["low/*.pyi"],
            feedback_role_deps=["low"],
            role_deps=["low"],
            star_role_deps=["low"],
            stub_role_deps=["low"],
            src_pattern="{unit_dir}/lib/{unit_name}.py",
        )
        self.impl_role_test = role_registry.RoleDefinition(
            role_name="test",
            guide_path="guides/test.md",
            writable_file_patterns=["tests/*.py"],
            readonly_file_patterns=["low/*.pyi"],
            feedback_role_deps=["low"],
            role_deps=["low"],
            star_role_deps=["low"],
            stub_role_deps=["low"],
            src_pattern="{unit_dir}/tests/{unit_name}_test.py",
        )
        self.spec_role_planning = role_registry.RoleDefinition(
            role_name="planning",
            guide_path="guides/planning.md",
            writable_file_patterns=["planning/*.md"],
            readonly_file_patterns=["high/*.md"],
            feedback_role_deps=["high"],
            role_deps=["high"],
            star_role_deps=["planning"],
            stub_role_deps=[],
            src_pattern="{unit_dir}/planning/{unit_name}.md",
        )
        self.role_qa = role_registry.RoleDefinition(
            role_name="qa",
            guide_path="guides/qa.md",
            writable_file_patterns=["qa/*.md"],
            readonly_file_patterns=["lib/*.py", "tests/*.py"],
            feedback_role_deps=["lib", "test"],
            role_deps=["lib", "test"],
            star_role_deps=["qa"],
            stub_role_deps=[],
            src_pattern="{unit_dir}/qa/{unit_name}.md",
        )

    def test_partitioning_dirty_roles_into_topological_waves(self) -> None:
        """Scenario 1: Evaluates DAG queues and partitions unblocked dirty roles."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.spec_role_high,
                self.spec_role_low,
                self.impl_role_lib,
                self.impl_role_test,
            ]
        )
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
                "low": (((), ([_make_item("low/unit.pyi", "low", is_ready=False)]))),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            waves = coord.compute_execution_waves("pkg_a")
            self.assertEqual(len(waves), 1)
            self.assertEqual(len(waves[0]), 1)
            self.assertEqual(waves[0][0].role_name, "high")
            self.assertEqual(waves[0][0].ready_targets, ("high/unit.md",))

    def test_separating_specification_roles_into_single_role_waves(self) -> None:
        """Scenario 2: Separates sequential specification roles into single-role waves."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.spec_role_high,
                self.spec_role_low,
            ]
        )
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
                "low": (([_make_item("low/unit.pyi", "low")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            waves = coord.compute_execution_waves("pkg_a")
            self.assertEqual(len(waves), 2)
            # High is dependency of low, so wave 0 is high and wave 1 is low
            self.assertEqual(waves[0][0].role_name, "high")
            self.assertEqual(waves[1][0].role_name, "low")

    def test_grouping_independent_implementation_roles_into_parallel_waves(
        self,
    ) -> None:
        """Scenario 3: Groups unblocked implementation roles with stub dependencies into a parallel wave."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.impl_role_lib,
                self.impl_role_test,
            ]
        )
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/unit.py", "lib")], ())),
                "test": (([_make_item("tests/unit_test.py", "test")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            waves = coord.compute_execution_waves("pkg_a")
            self.assertEqual(len(waves), 1)
            # Both lib and test clustered into wave 0
            roles_in_wave = {d.role_name for d in waves[0]}
            self.assertEqual(roles_in_wave, {"lib", "test"})

    def test_iterative_wave_execution_until_dag_convergence(self) -> None:
        """Scenario 4: Waves execute iteratively until all units evaluate clean."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/unit.py", "lib")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class ConvergenceHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                fake_work.queue_data["lib"] = ((), ())
                return super().dispatch_role(dispatch)

        harness = ConvergenceHarness(
            {
                "handle_lib": subagent_coordinator.RoleRoundResult(
                    role="lib",
                    status="clean",
                    submitted_targets=("lib/unit.py",),
                    telemetry=subagent_coordinator.TokenUsage(100, 20, 50, 170, 0.005),
                ),
            }
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.total_waves, 1)
            self.assertEqual(summary.submitted_count, 1)
            self.assertEqual(summary.blamed_count, 0)
            self.assertEqual(summary.total_telemetry.total_tokens, 170)
            self.assertAlmostEqual(summary.total_telemetry.cost_usd, 0.005)

    def test_early_termination_upon_role_failure(self) -> None:
        """Scenario 5: Execution terminates early when a subagent round reports failure."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high, self.spec_role_low])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
                "low": (([_make_item("low/unit.pyi", "low")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        harness = FakeHarnessAdapter(
            {
                "handle_high": subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="failed",
                    failure_reason="Syntax error in spec",
                )
            }
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertFalse(summary.is_converged)
            self.assertEqual(summary.total_waves, 1)
            self.assertIn("Syntax error in spec", summary.status_message)

    def test_cumulative_token_telemetry_aggregation(self) -> None:
        """Scenario 6: Aggregates total token usage into cumulative financial expenditure."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.impl_role_test])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/unit.py", "lib")], ())),
                "test": (([_make_item("tests/unit_test.py", "test")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class AggregationHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                fake_work.queue_data[dispatch.role_name] = ((), ())
                return super().dispatch_role(dispatch)

        harness = AggregationHarness(
            {
                "handle_lib": subagent_coordinator.RoleRoundResult(
                    role="lib",
                    status="clean",
                    submitted_targets=("lib/unit.py",),
                    telemetry=subagent_coordinator.TokenUsage(
                        1000, 500, 200, 1700, 0.015
                    ),
                ),
                "handle_test": subagent_coordinator.RoleRoundResult(
                    role="test",
                    status="clean",
                    submitted_targets=("tests/unit_test.py",),
                    telemetry=subagent_coordinator.TokenUsage(
                        2000, 1000, 400, 3400, 0.030
                    ),
                ),
            }
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.total_telemetry.input_tokens, 3000)
            self.assertEqual(summary.total_telemetry.cached_tokens, 1500)
            self.assertEqual(summary.total_telemetry.output_tokens, 600)
            self.assertEqual(summary.total_telemetry.total_tokens, 5100)
            self.assertAlmostEqual(summary.total_telemetry.cost_usd, 0.045)

    def test_auto_commissioning_absent_role_workspaces_before_dispatch(self) -> None:
        """Scenario 7: Commissions absent role workspace via provision before dispatch."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            waves = coord.compute_execution_waves("pkg_a")
            self.assertEqual(len(waves), 1)
            self.assertIn(("high", "pkg_a"), self.fake_provisioner.commissioned)

    def test_target_role_boundary_filtering(self) -> None:
        """Scenario 8: Restricts execution waves up to target role boundary."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.spec_role_high,
                self.spec_role_low,
                self.impl_role_lib,
                self.impl_role_test,
            ]
        )
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
                "low": (([_make_item("low/unit.pyi", "low")], ())),
                "lib": (([_make_item("lib/unit.py", "lib")], ())),
                "test": (([_make_item("tests/unit_test.py", "test")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            waves = coord.compute_execution_waves("pkg_a", target_role="low")
            role_names = [d.role_name for wave in waves for d in wave]
            self.assertIn("high", role_names)
            self.assertIn("low", role_names)
            self.assertNotIn("lib", role_names)
            self.assertNotIn("test", role_names)

    def test_orchestrate_resets_preexisting_workspaces_on_startup(self) -> None:
        """Scenario 9: Resets preexisting role workspace directories on orchestration startup."""
        tmp_dir = tempfile.mkdtemp()
        try:
            fake_reg = FakeWorkspaceRegistry([self.spec_role_high], base_dir=tmp_dir)
            ws_dir = os.path.join(tmp_dir, "high_pkg_a")
            os.makedirs(ws_dir, exist_ok=True)
            stale_file = os.path.join(ws_dir, "stale.txt")
            with open(stale_file, "w") as f:
                f.write("stale")
            self.assertTrue(os.path.isfile(stale_file))

            fake_work = FakeWorkspaceWorkManager(
                {
                    "high": ((), ()),
                }
            )
            self.registry.register_instance(
                fake_reg,
                keys=[role_registry.WorkspaceRegistry],
                tier=agent_session.agent_session,
            )
            self.registry.register_instance(
                fake_work,
                keys=[work.WorkspaceWorkManager],
                tier=agent_session.agent_session,
            )

            harness = FakeHarnessAdapter({})

            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                summary = coord.orchestrate("pkg_a", harness)
                self.assertTrue(summary.is_converged)
                self.assertFalse(os.path.exists(ws_dir))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_orchestrate_deletes_workspaces_on_clean_convergence(self) -> None:
        """Scenario 10: Automatically deletes provisioned role workspaces upon clean convergence."""
        tmp_dir = tempfile.mkdtemp()
        try:
            fake_reg = FakeWorkspaceRegistry([self.spec_role_high], base_dir=tmp_dir)
            ws_dir = os.path.join(tmp_dir, "high_pkg_a")
            fake_work = FakeWorkspaceWorkManager(
                {
                    "high": (([_make_item("high/unit.md", "high")], ())),
                }
            )
            self.registry.register_instance(
                fake_reg,
                keys=[role_registry.WorkspaceRegistry],
                tier=agent_session.agent_session,
            )
            self.registry.register_instance(
                fake_work,
                keys=[work.WorkspaceWorkManager],
                tier=agent_session.agent_session,
            )

            class CleanupHarness(FakeHarnessAdapter):
                def dispatch_role(
                    self, dispatch: subagent_coordinator.RoleDispatch
                ) -> str:
                    os.makedirs(ws_dir, exist_ok=True)
                    fake_work.queue_data["high"] = ((), ())
                    return "h_high"

            harness = CleanupHarness(
                {
                    "h_high": subagent_coordinator.RoleRoundResult(
                        role="high",
                        status="clean",
                        submitted_targets=("high/unit.md",),
                    ),
                }
            )

            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
                self.assertTrue(summary.is_converged)
                self.assertFalse(os.path.exists(ws_dir))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_dynamic_polling_with_delayed_worker(self) -> None:
        """Scenario 4: Continuous non-blocking polling and dynamic supervisor loop."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        poll_calls = 0

        class PollingHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal poll_calls
                poll_calls += 1
                if poll_calls < 2:
                    return None
                fake_work.queue_data["high"] = ((), ())
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="clean",
                    submitted_targets=("high/unit.md",),
                )

        harness = PollingHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            self.assertGreaterEqual(poll_calls, 2)
            self.assertEqual(summary.submitted_count, 1)

    def test_orchestrate_restricts_to_target_node_boundary(self) -> None:
        """Scenario 10: Restricting execution to a target unit and its transitive dependencies."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class SingleRoundHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                fake_work.queue_data["high"] = ((), ())
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="clean",
                    submitted_targets=("high/unit.md",),
                )

        harness = SingleRoundHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
                target_node="//pkg_a/parts/mod:unit#high",
            )
            self.assertTrue(summary.is_converged)
            self.assertEqual(fake_work.last_target_unit, "//pkg_a/parts/mod:unit#high")

    def test_orchestrate_halts_upon_consecutive_unproductive_rounds(self) -> None:
        """Scenario 10: Halting orchestration upon consecutive unproductive round impasse."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class UnproductiveHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="unresolved",
                    submitted_targets=(),
                    blamed_targets=(),
                )

        harness = UnproductiveHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
                max_unproductive_rounds=2,
            )
            self.assertFalse(summary.is_converged)
            self.assertIn(
                "made no progress (0 submitted, 0 blamed) for 2 consecutive rounds",
                summary.status_message,
            )
            self.assertEqual(summary.total_waves, 2)
            self.assertEqual(harness.dispatches[0].task_prompt, "")
            self.assertIn("CRITICAL REMINDER", harness.dispatches[1].task_prompt)

    def test_orchestrate_unproductive_rounds_defaults_to_five(self) -> None:
        """Scenario 10: Unconfigured max_unproductive_rounds defaults to 5 rounds before halting."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class UnproductiveHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="unresolved",
                    submitted_targets=(),
                    blamed_targets=(),
                )

        harness = UnproductiveHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
            )
            self.assertFalse(summary.is_converged)
            self.assertIn(
                "made no progress (0 submitted, 0 blamed) for 5 consecutive rounds",
                summary.status_message,
            )
            self.assertEqual(summary.total_waves, 5)

    def test_orchestrate_unproductive_rounds_suppressed_when_targets_resolved(
        self,
    ) -> None:
        """Scenario 10 & 12: MUST suppress unproductive rounds and scolding reminders when assigned targets are resolved in repository."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/unit.md", "high")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class ResolvingUnproductiveHarness(FakeHarnessAdapter):
            def __init__(self, work_mgr: FakeWorkspaceWorkManager) -> None:
                super().__init__()
                self.work_mgr = work_mgr

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                # Simulate harness failing to recognize submission (0 submitted, 0 blamed),
                # but target was actually cleaned/resolved in the repository during the round
                self.work_mgr.queue_data["high"] = ((), ())
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="unresolved",
                    submitted_targets=(),
                    blamed_targets=(),
                )

        harness = ResolvingUnproductiveHarness(fake_work)

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
                max_unproductive_rounds=2,
            )
            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.total_waves, 1)
            self.assertEqual(harness.dispatches[0].task_prompt, "")

    def test_orchestrate_unproductive_rounds_resets_and_omits_reminder_when_resolved(
        self,
    ) -> None:
        """Scenario 10 & 12: MUST reset unproductive count and omit reminder on subsequent dispatch when resolved."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": ([_make_item("high/unit_a.md", "high")], ()),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        call_count = [0]

        class MultiRoundResolvingHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                call_count[0] += 1
                if call_count[0] == 1:
                    # Unit A was resolved, now Unit B is ready
                    fake_work.queue_data["high"] = (
                        [_make_item("high/unit_b.md", "high")],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="high",
                        status="unresolved",
                        submitted_targets=(),
                        blamed_targets=(),
                    )
                else:
                    # Unit B is submitted
                    fake_work.queue_data["high"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="high",
                        status="clean",
                        submitted_targets=("high/unit_b.md",),
                        blamed_targets=(),
                    )

        harness = MultiRoundResolvingHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
                max_unproductive_rounds=2,
            )
            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.total_waves, 2)
            # Dispatch 2 must NOT have the critical reminder scolding directive
            self.assertEqual(harness.dispatches[0].task_prompt, "")
            self.assertEqual(harness.dispatches[1].task_prompt, "")

    def test_resolve_model_parameters_extracts_unproductive_rounds(self) -> None:
        """Requirement: MUST resolve batch size, timeout, and max unproductive rounds from model configuration."""
        tmp_dir = tempfile.mkdtemp()
        try:
            cfg_file = os.path.join(tmp_dir, "model_configs.toml")
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write(
                    "max_unproductive_rounds = 7\n\n[models.moe_model]\nbatch_size = 4\nconversation_max_tokens = 45000\nmax_unproductive_rounds = 12\n"
                )

            batch, tokens, unprod, concurrent = resolve_model_parameters(tmp_dir, "moe_model")
            self.assertEqual(batch, 4)
            self.assertEqual(tokens, 45000)
            self.assertEqual(unprod, 12)
            self.assertIsNone(concurrent)

            # Test top-level fallback
            batch2, tokens2, unprod2, concurrent2 = resolve_model_parameters(
                tmp_dir, "unknown_model"
            )
            self.assertIsNone(batch2)
            self.assertIsNone(tokens2)
            self.assertEqual(unprod2, 7)
            self.assertIsNone(concurrent2)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_resolve_model_parameters_falls_back_to_candidate_config(self) -> None:
        """Requirement: MUST resolve model configuration from candidate path when absent in repo root."""
        tmp_dir = tempfile.mkdtemp()
        cand_dir = tempfile.mkdtemp()
        cfg_env_key = f"{app_info.ENV_PREFIX}_MODEL_CONFIG_FILE"
        old_env = os.environ.get(cfg_env_key)
        try:
            cand_cfg = os.path.join(cand_dir, "model_configs.toml")
            with open(cand_cfg, "w", encoding="utf-8") as f:
                f.write(
                    "[models.qwen_test]\nsubagent_batch_size = 3\nconversation_max_tokens = 96000\nmax_unproductive_rounds = 3\nconcurrent_subagents = 1\n"
                )
            os.environ[cfg_env_key] = cand_cfg

            batch, tokens, unprod, concurrent = resolve_model_parameters(tmp_dir, "qwen_test")
            self.assertEqual(batch, 3)
            self.assertEqual(tokens, 96000)
            self.assertEqual(unprod, 3)
            self.assertEqual(concurrent, 1)
        finally:
            if old_env is not None:
                os.environ[cfg_env_key] = old_env
            else:
                os.environ.pop(cfg_env_key, None)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            shutil.rmtree(cand_dir, ignore_errors=True)

    def test_resolve_model_parameters_validates_concurrent_subagents(self) -> None:
        """Requirement: MUST validate concurrent_subagents == 1 and disallow for antigravity models."""
        tmp_dir = tempfile.mkdtemp()
        try:
            cfg_file = os.path.join(tmp_dir, "model_configs.toml")
            # 1. Invalid value 2
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write("[models.invalid_subagents]\nconcurrent_subagents = 2\n")
            with self.assertRaises(ValueError) as ctx:
                resolve_model_parameters(tmp_dir, "invalid_subagents")
            self.assertIn("only 1 is supported", str(ctx.exception))

            # 2. Antigravity harness rejection
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write("[models.ag_model]\nharness = 'antigravity'\nconcurrent_subagents = 1\n")
            with self.assertRaises(ValueError) as ctx2:
                resolve_model_parameters(tmp_dir, "ag_model")
            self.assertIn("antigravity", str(ctx2.exception))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_stress_multi_wave_deep_diamond_and_star_dependency_hierarchy(self) -> None:
        """Requirement: MUST iterate through multi-wave deep diamond and star dependency hierarchies until convergence."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.spec_role_high,
                self.spec_role_planning,
                self.spec_role_low,
                self.impl_role_lib,
                self.impl_role_test,
                self.role_qa,
            ]
        )

        # 13 targets total across 5 roles
        high_targets = ("high/core.md", "high/utils.md")
        planning_targets = (
            "planning/core.md",
            "planning/utils.md",
            "planning/aggregator.md",
        )
        low_targets = ("low/core.pyi", "low/utils.pyi", "low/aggregator.pyi")
        lib_targets = ("lib/core.py", "lib/utils.py", "lib/aggregator.py")
        test_targets = (
            "tests/core_test.py",
            "tests/utils_test.py",
            "tests/aggregator_test.py",
        )
        qa_targets = ("qa/report.md",)

        # Initial queue: high is ready; all downstream are blocked
        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item(t, "high") for t in high_targets], ())),
                "planning": (
                    (
                        (),
                        [
                            _make_item(t, "planning", is_ready=False)
                            for t in planning_targets
                        ],
                    )
                ),
                "low": (
                    ((), [_make_item(t, "low", is_ready=False) for t in low_targets])
                ),
                "lib": (
                    ((), [_make_item(t, "lib", is_ready=False) for t in lib_targets])
                ),
                "test": (
                    ((), [_make_item(t, "test", is_ready=False) for t in test_targets])
                ),
                "qa": (((), [_make_item(t, "qa", is_ready=False) for t in qa_targets])),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_order: List[str] = []

        class StressMultiWaveHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                dispatched_order.append(dispatch.role_name)
                return f"h_{dispatch.role_name}"

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                role = task_handle.replace("h_", "")
                if role == "high":
                    fake_work.queue_data["high"] = ((), ())
                    fake_work.queue_data["planning"] = (
                        [_make_item(t, "planning") for t in planning_targets],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="high",
                        status="clean",
                        submitted_targets=high_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            100, 20, 30, 150, 0.002
                        ),
                    )
                elif role == "planning":
                    fake_work.queue_data["planning"] = ((), ())
                    fake_work.queue_data["low"] = (
                        [_make_item(t, "low") for t in low_targets],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="planning",
                        status="clean",
                        submitted_targets=planning_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            200, 50, 60, 310, 0.004
                        ),
                    )
                elif role == "low":
                    fake_work.queue_data["low"] = ((), ())
                    fake_work.queue_data["lib"] = (
                        [_make_item(t, "lib") for t in lib_targets],
                        (),
                    )
                    fake_work.queue_data["test"] = (
                        [_make_item(t, "test") for t in test_targets],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="low",
                        status="clean",
                        submitted_targets=low_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            300, 80, 90, 470, 0.006
                        ),
                    )
                elif role == "lib":
                    fake_work.queue_data["lib"] = ((), ())
                    # QA remains blocked until test also completes
                    if not fake_work.queue_data["test"][0]:
                        fake_work.queue_data["qa"] = (
                            [_make_item(t, "qa") for t in qa_targets],
                            (),
                        )
                    return subagent_coordinator.RoleRoundResult(
                        role="lib",
                        status="clean",
                        submitted_targets=lib_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            400, 100, 120, 620, 0.008
                        ),
                    )
                elif role == "test":
                    fake_work.queue_data["test"] = ((), ())
                    # QA unblocks when lib is also clean
                    if not fake_work.queue_data["lib"][0]:
                        fake_work.queue_data["qa"] = (
                            [_make_item(t, "qa") for t in qa_targets],
                            (),
                        )
                    return subagent_coordinator.RoleRoundResult(
                        role="test",
                        status="clean",
                        submitted_targets=test_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            400, 100, 120, 620, 0.008
                        ),
                    )
                elif role == "qa":
                    fake_work.queue_data["qa"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="qa",
                        status="clean",
                        submitted_targets=qa_targets,
                        telemetry=subagent_coordinator.TokenUsage(
                            150, 30, 40, 220, 0.003
                        ),
                    )
                return None

        harness = StressMultiWaveHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)

            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.submitted_count, 15)
            self.assertEqual(summary.blamed_count, 0)
            self.assertEqual(summary.total_waves, 5)
            # High was dispatched first, then planning, then low, then lib & test concurrently, then qa
            self.assertEqual(dispatched_order[0], "high")
            self.assertEqual(dispatched_order[1], "planning")
            self.assertEqual(dispatched_order[2], "low")
            self.assertIn("lib", dispatched_order[3:5])
            self.assertIn("test", dispatched_order[3:5])
            self.assertEqual(dispatched_order[5], "qa")
            self.assertGreater(summary.total_telemetry.total_tokens, 0)
            self.assertGreater(summary.total_telemetry.cost_usd, 0.0)

    def test_stress_upstream_blame_feedback_propagation_across_wave_barriers(
        self,
    ) -> None:
        """Requirement: MUST propagate blame defects across wave barriers, blocking dependents until fixed."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.spec_role_high,
                self.spec_role_low,
                self.impl_role_lib,
            ]
        )

        fake_work = FakeWorkspaceWorkManager(
            {
                "high": (([_make_item("high/core.md", "high")], ())),
                "low": (((), [_make_item("low/core.pyi", "low", is_ready=False)])),
                "lib": (((), [_make_item("lib/core.py", "lib", is_ready=False)])),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        lib_rounds = 0
        low_rounds = 0

        class BlameHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal lib_rounds, low_rounds
                role = task_handle.replace("handle_", "")
                if role == "high":
                    fake_work.queue_data["high"] = ((), ())
                    fake_work.queue_data["low"] = (
                        [_make_item("low/core.pyi", "low")],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="high",
                        status="clean",
                        submitted_targets=("high/core.md",),
                    )
                elif role == "low":
                    low_rounds += 1
                    fake_work.queue_data["low"] = ((), ())
                    fake_work.queue_data["lib"] = (
                        [_make_item("lib/core.py", "lib")],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="low",
                        status="clean",
                        submitted_targets=("low/core.pyi",),
                    )
                elif role == "lib":
                    lib_rounds += 1
                    if lib_rounds == 1:
                        # Round 1 blames low for missing contract specification
                        fake_work.queue_data["lib"] = (
                            (),
                            [_make_item("lib/core.py", "lib", is_ready=False)],
                        )
                        fake_work.queue_data["low"] = (
                            [_make_item("low/core.pyi", "low")],
                            (),
                        )
                        return subagent_coordinator.RoleRoundResult(
                            role="lib",
                            status="blamed",
                            submitted_targets=(),
                            blamed_targets=("low/core.pyi",),
                        )
                    else:
                        # Round 2 completes cleanly after low has been fixed
                        fake_work.queue_data["lib"] = ((), ())
                        return subagent_coordinator.RoleRoundResult(
                            role="lib",
                            status="clean",
                            submitted_targets=("lib/core.py",),
                        )
                return None

        harness = BlameHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)

            self.assertTrue(summary.is_converged)
            self.assertEqual(summary.blamed_count, 1)
            self.assertEqual(
                summary.submitted_count, 4
            )  # high (1), low (1), low fix (1), lib clean (1)
            self.assertEqual(
                low_rounds, 2
            )  # low ran initially and then ran again to fix blame
            self.assertEqual(lib_rounds, 2)  # lib ran, blamed, then ran again to submit

    def test_stress_wave_barriers_block_downstream_until_all_parallel_prerequisites_succeed(
        self,
    ) -> None:
        """Requirement: MUST enforce wave barriers preventing downstream execution until all parallel dependencies succeed."""
        fake_reg = FakeWorkspaceRegistry(
            [
                self.impl_role_lib,
                self.impl_role_test,
                self.role_qa,
            ]
        )

        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/unit.py", "lib")], ())),
                "test": (([_make_item("tests/unit_test.py", "test")], ())),
                "qa": (((), [_make_item("qa/report.md", "qa", is_ready=False)])),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        test_poll_count = 0
        qa_dispatched_too_early = False

        class BarrierHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                nonlocal qa_dispatched_too_early
                if dispatch.role_name == "qa":
                    # If qa is dispatched while test is still not finished, barrier was violated
                    if fake_work.queue_data["test"][0] or test_poll_count < 2:
                        qa_dispatched_too_early = True
                return super().dispatch_role(dispatch)

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal test_poll_count
                role = task_handle.replace("handle_", "")
                if role == "lib":
                    fake_work.queue_data["lib"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="lib",
                        status="clean",
                        submitted_targets=("lib/unit.py",),
                    )
                elif role == "test":
                    test_poll_count += 1
                    if test_poll_count < 2:
                        # test still executing during first poll
                        return None
                    fake_work.queue_data["test"] = ((), ())
                    fake_work.queue_data["qa"] = (
                        [_make_item("qa/report.md", "qa")],
                        (),
                    )
                    return subagent_coordinator.RoleRoundResult(
                        role="test",
                        status="clean",
                        submitted_targets=("tests/unit_test.py",),
                    )
                elif role == "qa":
                    fake_work.queue_data["qa"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="qa",
                        status="clean",
                        submitted_targets=("qa/report.md",),
                    )
                return None

        harness = BarrierHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)

            self.assertTrue(summary.is_converged)
            self.assertFalse(qa_dispatched_too_early)
            self.assertEqual(summary.submitted_count, 3)

    def test_stress_orphan_workspaces_decommissioned_and_workers_interrupted_on_cancellation(
        self,
    ) -> None:
        """Requirement: MUST interrupt active workers and delete provisioned workspaces when cancelled."""
        tmp_dir = tempfile.mkdtemp()
        try:
            ws_high = os.path.join(tmp_dir, "high_pkg_a")
            ws_low = os.path.join(tmp_dir, "low_pkg_a")
            os.makedirs(ws_high, exist_ok=True)
            os.makedirs(ws_low, exist_ok=True)

            fake_reg = FakeWorkspaceRegistry(
                [self.spec_role_high, self.spec_role_low],
                base_dir=tmp_dir,
            )
            fake_work = FakeWorkspaceWorkManager(
                {
                    "high": (([_make_item("high/core.md", "high")], ())),
                    "low": (((), [_make_item("low/core.pyi", "low", is_ready=False)])),
                }
            )
            self.registry.register_instance(
                fake_reg,
                keys=[role_registry.WorkspaceRegistry],
                tier=agent_session.agent_session,
            )
            self.registry.register_instance(
                fake_work,
                keys=[work.WorkspaceWorkManager],
                tier=agent_session.agent_session,
            )

            class CancelHarness(FakeHarnessAdapter):
                def poll_role(
                    self, task_handle: str
                ) -> Optional[subagent_coordinator.RoleRoundResult]:
                    # Re-create ws_low as if provisioned during execution
                    os.makedirs(ws_low, exist_ok=True)
                    # Simulate user cancellation via SIGINT (KeyboardInterrupt)
                    raise KeyboardInterrupt("Simulated Ctrl+C cancellation")

            harness = CancelHarness()

            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                with self.assertRaises(KeyboardInterrupt):
                    coord.orchestrate(
                        "pkg_a", harness, poll_interval=0.001, repo_root=tmp_dir
                    )

            # Assert running worker was interrupted
            self.assertIn("handle_high", harness.interrupted)
            # Assert orphan workspaces were cleanly decommissioned from disk
            self.assertFalse(os.path.exists(ws_high))
            self.assertFalse(os.path.exists(ws_low))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_orchestrate_fused_role_supervision(self) -> None:
        """Scenario 13: Supervising fused role worker with verification, retries, and atomic harvest."""
        with tempfile.TemporaryDirectory() as repo_root:
            fused_role = role_registry.RoleDefinition(
                role_name="baseline",
                guide_path="guides/baseline.md",
                writable_file_patterns=["lib/*.py", "tests/*.py"],
                readonly_file_patterns=["low/*.pyi"],
                feedback_role_deps=[],
                role_deps=[],
                star_role_deps=[],
                stub_role_deps=[],
                fused_roles=["lib", "test", "qa", "coverage"],
            )
            fake_reg = FakeWorkspaceRegistry([fused_role], base_dir=repo_root)
            fake_work = FakeWorkspaceWorkManager(
                {
                    "baseline": (
                        ([_make_item("staging/parts/alpha/lib/alpha.py", "lib")], ())
                    ),
                }
            )
            self.registry.register_instance(
                fake_reg,
                keys=[role_registry.WorkspaceRegistry],
                tier=agent_session.agent_session,
            )
            self.registry.register_instance(
                fake_work,
                keys=[work.WorkspaceWorkManager],
                tier=agent_session.agent_session,
            )

            class FusedHarness(FakeHarnessAdapter):
                def poll_role(
                    self, task_handle: str
                ) -> Optional[subagent_coordinator.RoleRoundResult]:
                    fake_work.queue_data["baseline"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="baseline",
                        status="clean",
                        submitted_targets=(),
                    )

            harness = FusedHarness()

            ws_dir = fake_reg.compute_workspace_dir(
                "baseline", dir_scope="staging", repo_root=repo_root
            )
            os.makedirs(ws_dir, exist_ok=True)
            with open(
                os.path.join(ws_dir, app_info.DEFAULT_ROLE_DESCRIPTOR),
                "w",
                encoding="utf-8",
            ) as f:
                json.dump(
                    {
                        "role": "baseline",
                        "dir_scope": "staging",
                        "fused_roles": ["lib", "test", "qa", "coverage"],
                    },
                    f,
                )

            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                summary = coord.orchestrate(
                    "staging", harness, poll_interval=0.001, repo_root=repo_root
                )
                self.assertTrue(summary.is_converged)

    def test_asynchronous_unblocked_dispatch_and_idle_worker_reaping(self) -> None:
        """Scenario 16: Coordinator dispatches unblocked roles asynchronously and reaps idle workers."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.impl_role_test])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/core.py", "lib")], ())),
                "test": (((), ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_roles: List[str] = []
        interrupted_handles: List[str] = []
        poll_count = 0

        class AsyncReapingHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                dispatched_roles.append(dispatch.role_name)
                return super().dispatch_role(dispatch)

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal poll_count
                role = task_handle.replace("handle_", "")
                if role == "lib":
                    poll_count += 1
                    # lib finishes work and unblocks test
                    fake_work.queue_data["lib"] = ((), ())
                    fake_work.queue_data["test"] = (
                        [_make_item("tests/core_test.py", "test")],
                        (),
                    )
                    if poll_count < 3:
                        # lib remains running/idling in harness past task completion
                        return None
                    return subagent_coordinator.RoleRoundResult(
                        role="lib",
                        status="clean",
                        submitted_targets=("lib/core.py",),
                    )
                elif role == "test":
                    fake_work.queue_data["test"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="test",
                        status="clean",
                        submitted_targets=("tests/core_test.py",),
                    )
                return None

            def interrupt_role(self, task_handle: str) -> None:
                interrupted_handles.append(task_handle)

        harness = AsyncReapingHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            # test was dispatched while lib was still active in harness
            self.assertIn("lib", dispatched_roles)
            self.assertIn("test", dispatched_roles)
            self.assertIn("handle_lib", interrupted_handles)

    def test_idle_worker_reaping_respects_grace_period(self) -> None:
        """Scenario 16: Coordinator respects initialization grace period before idle worker reaping."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/core.py", "lib")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        interrupted_handles: List[str] = []
        poll_count = 0
        fake_clock = [1000.0]

        class GracePeriodHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal poll_count
                poll_count += 1
                fake_work.queue_data["lib"] = ((), ())
                if poll_count < 3:
                    fake_clock[0] += 2.0
                    return None
                fake_clock[0] += 20.0
                if poll_count < 6:
                    return None
                return subagent_coordinator.RoleRoundResult(
                    role="lib",
                    status="clean",
                    submitted_targets=("lib/core.py",),
                )

            def interrupt_role(self, task_handle: str) -> None:
                interrupted_handles.append(task_handle)

        harness = GracePeriodHarness()

        with patch("time.time", side_effect=lambda: fake_clock[0]):
            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                summary = coord.orchestrate("pkg_a", harness, poll_interval=0.2)
                self.assertTrue(summary.is_converged)
                self.assertIn("handle_lib", interrupted_handles)

    def test_orchestrate_restarts_subagent_on_consecutive_identical_blame(self) -> None:
        """Scenario 17: Consecutive identical blame triggers worker restart and workspace wipe."""
        fake_reg = FakeWorkspaceRegistry([self.role_qa])
        work_states = [
            {"qa": (([_make_item("qa/core.md", "qa")], ()))},
            {"qa": (([_make_item("qa/core.md", "qa")], ()))},
            {"qa": (([_make_item("qa/core.md", "qa")], ()))},
            {"qa": (((), ()))},
        ]
        state_idx = [0]

        class DynamicWorkManager(FakeWorkspaceWorkManager):
            def compute_role_work_queue(
                self,
                role_name: str,
                dir_scope: str,
                repo_root: str,
                target_unit: Optional[str] = None,
            ) -> Tuple[Sequence[work.WorkQueueItem], Sequence[work.WorkQueueItem]]:
                idx = min(state_idx[0], len(work_states) - 1)
                return work_states[idx].get(role_name, ((), ()))

        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            DynamicWorkManager({}),
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        round_count = [0]
        interrupted_handles: List[str] = []

        class RepeatBlameHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                round_count[0] += 1
                state_idx[0] += 1
                if round_count[0] <= 2:
                    return subagent_coordinator.RoleRoundResult(
                        role="qa",
                        status="blamed",
                        blamed_targets=("lib/core.py",),
                    )
                return subagent_coordinator.RoleRoundResult(
                    role="qa",
                    status="clean",
                    submitted_targets=("qa/core.md",),
                )

            def interrupt_role(self, task_handle: str) -> None:
                interrupted_handles.append(task_handle)

        harness = RepeatBlameHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            init_commissioned = len(self.fake_provisioner.commissioned)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            self.assertGreater(
                len(self.fake_provisioner.commissioned), init_commissioned
            )
            self.assertEqual(summary.blamed_count, 2)
            self.assertEqual(summary.submitted_count, 1)

    def test_orchestrate_restarts_auditor_and_worker_on_consecutive_rejections(self) -> None:
        """Scenario 15: Two consecutive rejections between auditor and worker restart both roles."""
        tmp_dir = tempfile.mkdtemp()
        try:
            fake_reg = FakeWorkspaceRegistry(
                [self.impl_role_lib, self.role_qa], base_dir=tmp_dir
            )
            work_states = [
                {"lib": (([_make_item("pkg_a/lib/core.py", "lib")], ()))},
                {"lib": (([_make_item("pkg_a/lib/core.py", "lib")], ()))},
                {
                    "lib": (([_make_item("pkg_a/lib/core.py", "lib")], ())),
                    "qa": (([_make_item("pkg_a/lib/core.py", "qa")], ())),
                },
                {"lib": (((), ())), "qa": (((), ()))},
            ]
            state_idx = [0]

            class DynamicWorkManager(FakeWorkspaceWorkManager):
                def compute_role_work_queue(
                    self,
                    role_name: str,
                    dir_scope: str,
                    repo_root: str,
                    target_unit: Optional[str] = None,
                ) -> Tuple[Sequence[work.WorkQueueItem], Sequence[work.WorkQueueItem]]:
                    idx = min(state_idx[0], len(work_states) - 1)
                    return work_states[idx].get(role_name, ((), ()))

            self.registry.register_instance(
                fake_reg,
                keys=[role_registry.WorkspaceRegistry],
                tier=agent_session.agent_session,
            )
            self.registry.register_instance(
                DynamicWorkManager({}),
                keys=[work.WorkspaceWorkManager],
                tier=agent_session.agent_session,
            )

            round_count = [0]
            interrupted_handles: List[str] = []

            class RejectionHarness(FakeHarnessAdapter):
                def poll_role(
                    self, task_handle: str
                ) -> Optional[subagent_coordinator.RoleRoundResult]:
                    round_count[0] += 1
                    state_idx[0] += 1
                    if round_count[0] <= 2:
                        # Lib delivers rejections
                        ws_dir = fake_reg.compute_workspace_dir(
                            "lib", "pkg_a", tmp_dir
                        )
                        os.makedirs(ws_dir, exist_ok=True)
                        r_buf_p = os.path.join(ws_dir, ".autofab_reject_buffer.json")
                        with open(r_buf_p, "w", encoding="utf-8") as f:
                            json.dump(
                                [
                                    {
                                        "target": "pkg_a/lib/core.py",
                                        "worker": "lib",
                                        "auditor": "qa",
                                        "reason": f"Code is compliant (reject {round_count[0]})",
                                    }
                                ],
                                f,
                            )
                        return subagent_coordinator.RoleRoundResult(
                            role="lib",
                            status="clean",
                            submitted_targets=(),
                        )
                    # After 2 rejections and restart, lib submits code and qa passes
                    if "lib" in task_handle:
                        return subagent_coordinator.RoleRoundResult(
                            role="lib",
                            status="clean",
                            submitted_targets=("pkg_a/lib/core.py",),
                        )
                    return subagent_coordinator.RoleRoundResult(
                        role="qa",
                        status="clean",
                        submitted_targets=("pkg_a/lib/core.py",),
                    )

                def interrupt_role(self, task_handle: str) -> None:
                    interrupted_handles.append(task_handle)

            harness = RejectionHarness()

            with enter_phase(
                agent_session.agent_session, registry=self.registry
            ) as scope:
                coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
                init_commissioned = list(self.fake_provisioner.commissioned)
                summary = coord.orchestrate(
                    "pkg_a", harness, repo_root=tmp_dir, poll_interval=0.001
                )
                self.assertTrue(summary.is_converged)
                # Both lib and qa were recommissioned after 2nd rejection
                commissioned_after = self.fake_provisioner.commissioned[
                    len(init_commissioned) :
                ]
                recom_roles = [c[0] for c in commissioned_after]
                self.assertIn("lib", recom_roles)
                self.assertIn("qa", recom_roles)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_orchestrate_trips_circuit_breaker_on_tenth_restart_failure(self) -> None:
        """Scenario 17: Halting orchestration upon exceeding 10 restarts from repeated blame."""
        fake_reg = FakeWorkspaceRegistry([self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class EndlessBlameHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                return subagent_coordinator.RoleRoundResult(
                    role="qa",
                    status="blamed",
                    blamed_targets=("lib/core.py",),
                )

        harness = EndlessBlameHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertFalse(summary.is_converged)
            self.assertIn(
                "delivered identical blame repeatedly and exceeded max 10 restarts",
                summary.status_message,
            )

    def test_extract_blame_fingerprint_reads_committed_feedback_when_buffer_deleted(self) -> None:
        """Verify blame fingerprint distinguishes critiques from committed # FEEDBACK lines."""
        import tempfile
        from autofab.parts.subagent.lib import subagent_coordinator_impl

        with tempfile.TemporaryDirectory() as tmpdir:
            target_rel = "parts/x/pretense/x_pretense.py"
            target_abs = os.path.join(tmpdir, target_rel)
            os.makedirs(os.path.dirname(target_abs), exist_ok=True)

            with open(target_abs, "w", encoding="utf-8") as f:
                f.write("# FEEDBACK:\n# - [from:pretense_spec_qa] [slug:a.b] Detail: first issue\n")
            fp1 = subagent_coordinator_impl._extract_blame_fingerprint(
                tmpdir, [target_rel], repo_root=tmpdir
            )

            with open(target_abs, "w", encoding="utf-8") as f:
                f.write("# FEEDBACK:\n# - [from:pretense_spec_qa] [slug:c.d] Detail: second issue\n")
            fp2 = subagent_coordinator_impl._extract_blame_fingerprint(
                tmpdir, [target_rel], repo_root=tmpdir
            )

            self.assertNotEqual(fp1[1], "")
            self.assertNotEqual(fp1, fp2)

    def test_extract_blame_fingerprint_reads_event_log_when_buffer_deleted(self) -> None:
        """Verify blame fingerprint distinguishes latest [BLAME] critiques in workspace event log."""
        import tempfile
        from autofab.parts.subagent.lib import subagent_coordinator_impl

        with tempfile.TemporaryDirectory() as tmpdir:
            target_rel = "parts/x/pretense/x_pretense.py"
            log_path = os.path.join(tmpdir, ".autofab.log")

            with open(log_path, "w", encoding="utf-8") as f:
                f.write(f"[BLAME] {target_rel}: [slug:a.b] Detail: first critique\n")
            fp1 = subagent_coordinator_impl._extract_blame_fingerprint(
                tmpdir, [target_rel], repo_root=tmpdir
            )

            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[BLAME] {target_rel}: [slug:c.d] Detail: second critique\n")
            fp2 = subagent_coordinator_impl._extract_blame_fingerprint(
                tmpdir, [target_rel], repo_root=tmpdir
            )

            self.assertNotEqual(fp1[1], "")
            self.assertNotEqual(fp1, fp2)

    def test_orchestrate_resets_restart_counter_on_successful_submission(self) -> None:
        """Verifies that successful target submission resets the subagent restart counter."""
        fake_reg = FakeWorkspaceRegistry([self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        # Sequence: blame, blame (triggers restart 1), submit (resets counter to 0), blame, blame (triggers restart 1 again)
        responses = [
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="clean", submitted_targets=("qa/core.md",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
        ]

        class SequenceHarness(FakeHarnessAdapter):
            def __init__(self) -> None:
                super().__init__()
                self.restarted_count = 0

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                if responses:
                    return responses.pop(0)
                return subagent_coordinator.RoleRoundResult(role="qa", status="clean")

        harness = SequenceHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            import io
            from unittest.mock import patch

            with patch("sys.stdout", new_callable=io.StringIO) as mock_out:
                summary = coord.orchestrate(
                    "pkg_a", harness, poll_interval=0.001, max_waves=10
                )
                out = mock_out.getvalue()
            # After submit, the next restart should be restart 1/10, not 2/10
            self.assertIn("restart 1/10", out)
            self.assertNotIn("restart 2/10", out)

    def test_orchestrate_accumulates_restarts_and_injects_advisory_on_restart(
        self,
    ) -> None:
        """Verifies that distinct blame signatures do NOT reset restart counters (preventing infinite loops) and that circuit breaker advisories are injected."""
        fake_reg = FakeWorkspaceRegistry([self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        # Sequence:
        # blame lib/core_a.py twice (triggers restart 1/10)
        # next dispatch receives advisory in task_prompt
        # blame lib/core_b.py twice (triggers restart 2/10, NOT reset to 1/10!)
        responses = [
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core_a.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core_a.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core_b.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core_b.py",)
            ),
        ]
        dispatched_prompts: List[str] = []

        class DistinctBlameHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                dispatched_prompts.append(dispatch.task_prompt or "")
                return super().dispatch_role(dispatch)

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                if responses:
                    return responses.pop(0)
                return subagent_coordinator.RoleRoundResult(role="qa", status="clean")

        harness = DistinctBlameHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            import io
            from unittest.mock import patch

            with patch("sys.stdout", new_callable=io.StringIO) as mock_out:
                summary = coord.orchestrate(
                    "pkg_a", harness, poll_interval=0.001, max_waves=10
                )
                out = mock_out.getvalue()
            # Restarts must accumulate strictly to prevent degenerate agents from infinite loops
            self.assertIn("restart 1/10", out)
            self.assertIn("restart 2/10", out)
            # Circuit breaker advisory must be injected into task prompt
            self.assertTrue(
                any("CIRCUIT BREAKER ADVISORY" in p for p in dispatched_prompts)
            )

    def test_orchestrate_resets_restart_counter_when_author_submits_blamed_target(
        self,
    ) -> None:
        """Verifies that when an author submits a blamed target, other roles' consecutive blame tracking is reset."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (((), ())),
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        # Sequence:
        # 1. qa blames lib/core.py (consecutive = 1), unblocking lib
        # 2. lib submits lib/core.py (resets qa's blame state on lib/core.py)
        # 3. qa blames lib/core.py again (first blame on the newly submitted revision: consecutive = 1, NOT 2)
        # 4. qa blames lib/core.py again (consecutive = 2 -> triggers restart 1/10)
        qa_responses = [
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
            subagent_coordinator.RoleRoundResult(
                role="qa", status="blamed", blamed_targets=("lib/core.py",)
            ),
        ]
        lib_responses = [
            subagent_coordinator.RoleRoundResult(
                role="lib", status="clean", submitted_targets=("lib/core.py",)
            ),
        ]

        class MultiRoleHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                if "qa" in task_handle and qa_responses:
                    res = qa_responses.pop(0)
                    if res.status == "blamed" and lib_responses:
                        fake_work.queue_data["lib"] = (
                            [_make_item("lib/core.py", "lib")],
                            (),
                        )
                    return res
                if "lib" in task_handle and lib_responses:
                    res = lib_responses.pop(0)
                    fake_work.queue_data["lib"] = ((), ())
                    return res
                return subagent_coordinator.RoleRoundResult(role="qa", status="clean")

        harness = MultiRoleHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            import io
            from unittest.mock import patch

            with patch("sys.stdout", new_callable=io.StringIO) as mock_out:
                summary = coord.orchestrate(
                    "pkg_a", harness, poll_interval=0.001, max_waves=10
                )
                out = mock_out.getvalue()
            # Restart should occur only after the second blame post-submission (restart 1/10)
            self.assertIn("restart 1/10", out)
            self.assertNotIn("restart 2/10", out)

    def test_orchestrate_withholds_downstream_role_while_upstream_worker_active(
        self,
    ) -> None:
        """Requirement: MUST withhold downstream roles from concurrent dispatch while upstream dependency workers are actively executing."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/core.py", "lib")], ())),
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_roles: list[str] = []
        poll_calls = 0

        class ActiveUpstreamHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                dispatched_roles.append(dispatch.role_name)
                return f"h_{dispatch.role_name}"

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                nonlocal poll_calls
                poll_calls += 1
                if "lib" in task_handle:
                    if poll_calls < 3:
                        # lib is still actively working
                        return None
                    # lib finishes cleanly
                    fake_work.queue_data["lib"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="lib", status="clean", submitted_targets=("lib/core.py",)
                    )
                if "qa" in task_handle:
                    fake_work.queue_data["qa"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="qa", status="clean", submitted_targets=("qa/core.md",)
                    )
                return None

        harness = ActiveUpstreamHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a", harness, poll_interval=0.001, max_waves=10
            )
            self.assertTrue(summary.is_converged)
            # lib MUST be dispatched before qa is dispatched
            self.assertEqual(dispatched_roles[0], "lib")
            self.assertEqual(dispatched_roles[1], "qa")

    def test_orchestrate_withholds_downstream_role_when_upstream_also_ready_in_same_cycle(
        self,
    ) -> None:
        """Requirement: MUST withhold downstream roles when upstream dependencies are also ready in candidate queue."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("lib/core.py", "lib")], ())),
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_waves: list[list[str]] = []
        current_wave: list[str] = []

        class WaveTrackingHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                current_wave.append(dispatch.role_name)
                return f"h_{dispatch.role_name}"

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                if current_wave:
                    dispatched_waves.append(list(current_wave))
                    current_wave.clear()
                if "lib" in task_handle:
                    fake_work.queue_data["lib"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="lib", status="clean", submitted_targets=("lib/core.py",)
                    )
                if "qa" in task_handle:
                    fake_work.queue_data["qa"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="qa", status="clean", submitted_targets=("qa/core.md",)
                    )
                return None

        harness = WaveTrackingHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a", harness, poll_interval=0.001, max_waves=10
            )
            self.assertTrue(summary.is_converged)
            # In wave 1, only lib should have been dispatched; qa must have been withheld
            self.assertEqual(dispatched_waves[0], ["lib"])
            # In wave 2, qa is dispatched after lib completed
            self.assertEqual(dispatched_waves[1], ["qa"])

    def test_orchestrate_allows_downstream_role_on_different_unit_when_upstream_busy_on_another_unit(
        self,
    ) -> None:
        """Requirement: MUST allow downstream role dispatch on independent units when upstream role is active only on a different unit."""
        fake_reg = FakeWorkspaceRegistry([self.impl_role_lib, self.role_qa])
        fake_work = FakeWorkspaceWorkManager(
            {
                "lib": (([_make_item("pkg_a/lib/unit_b.py", "lib")], ())),
                "qa": (([_make_item("pkg_a/qa/unit_a.md", "qa")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_waves: list[list[str]] = []
        current_wave: list[str] = []

        class ConcurrentHarness(FakeHarnessAdapter):
            def dispatch_role(self, dispatch: subagent_coordinator.RoleDispatch) -> str:
                current_wave.append(dispatch.role_name)
                return f"h_{dispatch.role_name}"

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                if current_wave:
                    dispatched_waves.append(list(current_wave))
                    current_wave.clear()
                if "lib" in task_handle:
                    fake_work.queue_data["lib"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="lib",
                        status="clean",
                        submitted_targets=("pkg_a/lib/unit_b.py",),
                    )
                if "qa" in task_handle:
                    fake_work.queue_data["qa"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="qa",
                        status="clean",
                        submitted_targets=("pkg_a/qa/unit_a.md",),
                    )
                return None

        harness = ConcurrentHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a", harness, poll_interval=0.001, max_waves=10
            )
            self.assertTrue(summary.is_converged)
            # Both lib (on unit_b) and qa (on unit_a) MUST be dispatched in wave 1 concurrently!
            self.assertIn("lib", dispatched_waves[0])
            self.assertIn("qa", dispatched_waves[0])

    def test_orchestrator_pulls_and_seeds_pending_work_on_dispatch(self) -> None:
        """Scenario: Coordinator pulls files into preexisting workspace and seeds pending targets."""
        tmp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp_dir, ignore_errors=True)
        fake_reg = FakeWorkspaceRegistry([self.role_qa], base_dir=tmp_dir)
        fake_work = FakeWorkspaceWorkManager(
            {
                "qa": (([_make_item("qa/core.md", "qa")], ())),
            }
        )
        fake_sync = FakeWorkspaceSynchronizer()
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_sync,
            keys=[sync.WorkspaceSynchronizer],
            tier=agent_session.agent_session,
        )

        class ProvisioningFakeProvisioner(FakeWorkspaceProvisioner):
            def commission(
                self,
                role_name: str,
                dir_scope: str,
                repo_root: Optional[str] = None,
                custom_dest: Optional[str] = None,
                reset: bool = False,
                model: Optional[str] = None,
                **kwargs: Any,
            ) -> role_registry.WorkspaceDescriptor:
                desc = super().commission(
                    role_name,
                    dir_scope,
                    repo_root=repo_root,
                    custom_dest=custom_dest,
                    reset=reset,
                    model=model,
                    **kwargs,
                )
                target_dir = fake_reg.compute_workspace_dir(
                    role_name,
                    dir_scope=dir_scope,
                    repo_root=repo_root,
                    custom_dest=custom_dest,
                )
                os.makedirs(os.path.join(target_dir, "bin"), exist_ok=True)
                return desc

        self.registry.register_instance(
            ProvisioningFakeProvisioner(),
            keys=[provision.WorkspaceProvisioner],
            tier=agent_session.agent_session,
        )

        ws_dir = fake_reg.compute_workspace_dir(
            "qa", dir_scope="pkg_a", repo_root=tmp_dir
        )

        class SinglePassHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                fake_work.queue_data["qa"] = ((), ())
                return subagent_coordinator.RoleRoundResult(
                    role="qa",
                    status="clean",
                    submitted_targets=("qa/core.md",),
                )

        harness = SinglePassHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a", harness, poll_interval=0.001, repo_root=tmp_dir
            )
            self.assertTrue(summary.is_converged)
            self.assertTrue(len(fake_sync.pulled) > 0)
            self.assertIn(ws_dir, fake_work.pending)
            self.assertEqual(fake_work.pending[ws_dir], ["qa/core.md"])

    def test_orchestration_state_notifications(self) -> None:
        """Requirement: MUST update harness orchestration state across dispatch, harvest, and convergence."""
        fake_reg = FakeWorkspaceRegistry([self.spec_role_high])
        fake_work = FakeWorkspaceWorkManager(
            {"high": (([_make_item("high/core.md", "high")], ()))}
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        class StateNotifyingHarness(FakeHarnessAdapter):
            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                fake_work.queue_data["high"] = ((), ())
                return subagent_coordinator.RoleRoundResult(
                    role="high",
                    status="clean",
                    submitted_targets=("high/core.md",),
                )

        harness = StateNotifyingHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate("pkg_a", harness, poll_interval=0.001)
            self.assertTrue(summary.is_converged)
            self.assertTrue(len(harness.state_updates) >= 3)
            # Initial update
            self.assertEqual(harness.state_updates[0]["dir_scope"], "pkg_a")
            # Final update is converged
            self.assertTrue(harness.state_updates[-1]["converged"])

    def test_orchestrate_with_concurrent_subagents_mru_selection(self) -> None:
        """Requirement: MUST enforce single active worker and prioritize MRU role when concurrent_subagents == 1."""
        role_a = role_registry.RoleDefinition(
            role_name="role_a",
            guide_path="guides/a.md",
            writable_file_patterns=["parts/*/a/*.py"],
            readonly_file_patterns=[],
            feedback_role_deps=[],
            role_deps=[],
            star_role_deps=[],
            stub_role_deps=[],
            src_pattern="{unit_dir}/a/{unit_name}.py",
        )
        role_b = role_registry.RoleDefinition(
            role_name="role_b",
            guide_path="guides/b.md",
            writable_file_patterns=["parts/*/b/*.py"],
            readonly_file_patterns=[],
            feedback_role_deps=[],
            role_deps=[],
            star_role_deps=[],
            stub_role_deps=[],
            src_pattern="{unit_dir}/b/{unit_name}.py",
        )
        fake_reg = FakeWorkspaceRegistry([role_a, role_b])
        fake_work = FakeWorkspaceWorkManager(
            {
                "role_a": (([_make_item("parts/p/a/1.py", "role_a")], ())),
                "role_b": (([_make_item("parts/p/b/1.py", "role_b")], ())),
            }
        )
        self.registry.register_instance(
            fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier=agent_session.agent_session,
        )
        self.registry.register_instance(
            fake_work,
            keys=[work.WorkspaceWorkManager],
            tier=agent_session.agent_session,
        )

        dispatched_roles: List[str] = []
        active_counts: List[int] = []

        class ConcurrentHarness(FakeHarnessAdapter):
            def __init__(self) -> None:
                super().__init__()
                self.current_active = 0
                self.role_a_rounds = 0
                self.handle_to_role: Dict[str, str] = {}

            def dispatch_role(
                self, dispatch: subagent_coordinator.RoleDispatch
            ) -> str:
                self.current_active += 1
                active_counts.append(self.current_active)
                dispatched_roles.append(dispatch.role_name)
                h = super().dispatch_role(dispatch)
                self.handle_to_role[h] = dispatch.role_name
                return h

            def poll_role(
                self, task_handle: str
            ) -> Optional[subagent_coordinator.RoleRoundResult]:
                self.current_active -= 1
                role = self.handle_to_role.get(task_handle) or task_handle.replace("handle_", "")
                if role == "role_a":
                    self.role_a_rounds += 1
                    if self.role_a_rounds == 1:
                        # role_a still has more work unblocked!
                        fake_work.queue_data["role_a"] = (
                            ([_make_item("parts/p/a/2.py", "role_a")], ())
                        )
                    else:
                        fake_work.queue_data["role_a"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="role_a",
                        status="clean",
                        submitted_targets=("parts/p/a/1.py",),
                    )
                elif role == "role_b":
                    fake_work.queue_data["role_b"] = ((), ())
                    return subagent_coordinator.RoleRoundResult(
                        role="role_b",
                        status="clean",
                        submitted_targets=("parts/p/b/1.py",),
                    )
                return None

        harness = ConcurrentHarness()

        with enter_phase(agent_session.agent_session, registry=self.registry) as scope:
            coord = scope.get_singleton(subagent_coordinator.SubagentCoordinator)
            summary = coord.orchestrate(
                "pkg_a",
                harness,
                poll_interval=0.001,
                concurrent_subagents=1,
            )
            self.assertTrue(summary.is_converged)
            # Never more than 1 active worker simultaneously
            self.assertTrue(all(c == 1 for c in active_counts))
            # role_a ran first, then when both role_a and role_b were available,
            # role_a was chosen because it was most recently run!
            self.assertEqual(dispatched_roles, ["role_a", "role_a", "role_b"])


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T19:55:00Z
# LAST_CHANGED: 2026-11-09T22:10:00Z
# CHANGE: Test orchestration state notifications across dispatch and convergence
# COVERAGE_AUDIT: 2026-10-18T19:13:51Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

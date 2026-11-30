"""Unit tests for commands_impl aligned with low-level specifications."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from typing import Any, Dict, List, Optional, Sequence, Tuple

from support.lib.lifecycle import LifecycleTestCase, enter_phase
from autofab.parts.agent.lib import session as agent_session
from support.lib import app_info, experiments
from autofab.parts.control.lib import (
    attribution,
    submit,
)
from autofab.parts.metadata.lib import src_metadata
from autofab.parts.workspace_cli.lib import (
    coverage,
    check,
    commands,
    commands_impl,
    pending,
    work,
)
from autofab.parts.workspace.lib import (
    provision,
    role_registry,
    sync,
)


class FakeWorkspaceRegistry:
    tier = "agent_session"

    def __init__(
        self,
        roles: Sequence[role_registry.RoleDefinition],
        repo_root: Optional[str] = None,
    ) -> None:
        self.roles = list(roles)
        self.repo_root = repo_root

    def discover_repository_root(self, start_dir: Optional[str] = None) -> str:
        if self.repo_root:
            return self.repo_root
        if start_dir:
            parent = os.path.dirname(start_dir)
            if os.path.basename(start_dir).startswith("role_"):
                return parent
            return start_dir
        return "/fake_repo"

    def list_roles(
        self, repo_root: Optional[str] = None, dir_scope: Optional[str] = None
    ) -> Sequence[role_registry.RoleDefinition]:
        return self.roles

    def resolve_role_definition(
        self,
        role_name: str,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> role_registry.RoleDefinition:
        clean = role_name.split(":")[-1].strip().lower()
        for r in self.roles:
            if r.role_name == clean:
                return r
        return role_registry.RoleDefinition(
            role_name=clean,
            guide_path=f"guides/{clean}.md",
            writable_file_patterns=[f"{clean}/*"],
            readonly_file_patterns=[],
            feedback_role_deps=["lib", "test", "low", "planning", "high"],
            src_pattern=f"{clean}/{{unit_name}}.py",
        )

    def load_active_workspaces(
        self, repo_root: Optional[str] = None
    ) -> Sequence[role_registry.WorkspaceDescriptor]:
        return []


class FakeWorkspaceProvisioner:
    tier = "agent_session"

    def __init__(self, reg: FakeWorkspaceRegistry) -> None:
        self.reg = reg
        self.commissioned: List[Tuple[str, str, Optional[str]]] = []

    def commission(
        self,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        custom_dest: Optional[str] = None,
        reset: bool = False,
        model: Optional[str] = None,
    ) -> role_registry.WorkspaceDescriptor:
        self.commissioned.append((role_name, dir_scope, custom_dest))
        r_def = self.reg.resolve_role_definition(role_name, repo_root=repo_root)
        dest = custom_dest or f"/fake_dest/{role_name}"
        return role_registry.WorkspaceDescriptor(
            role_definition=r_def,
            workspace_dir=dest,
            main_repository_root=repo_root or "/fake_repo",
            directory_scope=dir_scope,
        )

    def copy_file_with_permissions(
        self,
        src: str,
        dst: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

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
    tier = "agent_session"

    def __init__(self) -> None:
        self.pulled: List[Tuple[str, str, str, str]] = []
        self.refreshed: List[Tuple[str, str, str, str]] = []

    def pull(
        self,
        workspace_dir: str,
        repo_root: str,
        role_name: str,
        dir_scope: str = "staging",
        silent: bool = False,
        delete_missing: bool = True,
    ) -> None:
        self.pulled.append((workspace_dir, repo_root, role_name, dir_scope))

    def refresh_system_files(
        self,
        workspace_dir: str,
        repo_root: str,
        role_name: str,
        dir_scope: str = "staging",
        silent: bool = False,
    ) -> None:
        self.refreshed.append((workspace_dir, repo_root, role_name, dir_scope))


class FakePendingManager:
    tier = "agent_session"

    def __init__(self) -> None:
        self.pending: List[str] = []

    def get_pending_work(self, ws_root: str) -> Sequence[str]:
        return list(self.pending)

    def is_pending_target_dirty(
        self,
        pt: str,
        ws_root: str,
        main_root: Optional[str] = None,
        role_name: Optional[str] = None,
    ) -> bool:
        return True

    def clear_pending_work(self, ws_root: str) -> None:
        self.pending = []

    def set_pending_work(
        self, ws_root: str, targets: Sequence[str], assigned_at: Optional[str] = None
    ) -> None:
        self.pending = list(targets)

    def remove_pending_target(self, ws_root: str, target: str) -> None:
        if target in self.pending:
            self.pending.remove(target)
            return

        def _norm(s: str) -> str:
            stem = os.path.splitext(os.path.basename(s.replace("\\", "/")))[0]
            changed = True
            while changed:
                changed = False
                for sfx in ("_pretense", "_test", "_impl"):
                    if stem.endswith(sfx):
                        stem = stem[: -len(sfx)]
                        changed = True
                        break
            return stem

        norm_t = _norm(target)
        for p in list(self.pending):
            if _norm(p) == norm_t:
                self.pending.remove(p)


class FakeWorkspaceWorkManager:
    tier = "agent_session"

    def __init__(self) -> None:
        self.ready_items: List[work.WorkQueueItem] = []
        self.blocked_items: List[work.WorkQueueItem] = []

    def compute_role_work_queue(
        self, role_name: str, dir_scope: str, repo_root: str
    ) -> Tuple[Sequence[work.WorkQueueItem], Sequence[work.WorkQueueItem]]:
        return self.ready_items, self.blocked_items

    def resolve_contract_files(
        self, target_file: str, workspace_root: str, role_name: Optional[str] = None
    ) -> Sequence[str]:
        return ()


class FakeSubmissionCoordinator:
    tier = "agent_session"

    def submit_target_file(
        self,
        target: str,
        summary: Optional[str] = None,
        repo_root: Optional[str] = None,
        workspace_root: Optional[str] = None,
        role_name: Optional[str] = None,
    ) -> submit.SubmissionOutcome:
        msg = f"[CHANGE] {target}: {summary}" if summary else f"[CHANGE] {target}"
        return submit.SubmissionOutcome(accepted=True, message=msg)

    def resolve_submit_target(
        self,
        target: str,
        repo_root: str,
        role_name: str,
        dir_scope: str = "staging",
    ) -> Tuple[Optional[str], Optional[str]]:
        if os.path.isfile(target):
            return target, os.path.splitext(os.path.basename(target))[0]
        cand = os.path.join(repo_root, target)
        if os.path.isfile(cand):
            return cand, os.path.splitext(os.path.basename(cand))[0]
        return None, None

    def parse_unit_from_file_path(
        self, file_path: str, repo_root: str
    ) -> Tuple[str, str, str]:
        rel = (
            os.path.relpath(file_path, repo_root).replace("\\", "/")
            if file_path.startswith(repo_root)
            else file_path.replace("\\", "/")
        )
        fname = os.path.basename(rel)
        stem = os.path.splitext(fname)[0]
        if stem.endswith("_test"):
            stem = stem[:-5]
        part_dir = os.path.dirname(os.path.dirname(rel))
        return part_dir, stem, ""


class FakeAttributionCoordinator:
    tier = "agent_session"

    def blame_culprit_file(
        self,
        culprit_file: str,
        critique: str,
        repo_root: Optional[str] = None,
        workspace_root: Optional[str] = None,
        caller_role: Optional[str] = None,
    ) -> attribution.AttributionOutcome:
        return attribution.AttributionOutcome(
            accepted=True,
            message=f"✔ Blamed {culprit_file}: {critique}",
            affected_nodes=(),
        )

    def fail_target_file(
        self,
        target_file: str,
        reason: Optional[str] = None,
        repo_root: Optional[str] = None,
        workspace_root: Optional[str] = None,
    ) -> attribution.AttributionOutcome:
        return attribution.AttributionOutcome(
            accepted=True,
            message=f"✔ Failed {target_file}: {reason}",
            affected_nodes=(),
        )


class FakeCoverageEvaluator:
    tier = "agent_session"

    def evaluate_coverage(
        self,
        target_or_impl: str,
        test_path: Optional[str] = None,
        repo_root: Optional[str] = None,
        threshold: float = 0.0,
        update_log: Optional[str] = None,
        max_spans: Optional[int] = None,
    ) -> coverage.ModuleCoverage:
        return coverage.ModuleCoverage(
            module_name="foo",
            test_name="foo_test",
            file_path="lib/foo.py",
            test_path="tests/foo_test.py",
            total_executable=10,
            covered=10,
            missed=0,
            coverage_pct=100.0,
            missing_lines=[],
            missing_ranges="",
            missing_spans=[],
            test_passed=True,
        )

    def format_coverage_report(
        self,
        cov: coverage.ModuleCoverage,
        threshold: float = 0.0,
        max_spans: Optional[int] = None,
    ) -> str:
        return f"Coverage report: {cov.coverage_pct}%"


class FakeWorkspaceChecker:
    tier = "agent_session"

    def __init__(self) -> None:
        self.checked: set[str] = set()
        self.check_exit_code = 0

    def run_get_work(
        self,
        dir_scope: Optional[str] = None,
        repo_root: Optional[str] = None,
        force: bool = False,
        batch_size: Optional[int] = None,
    ) -> int:
        return 0

    def run_check_files(
        self,
        target: Optional[str] = None,
        repo_root: Optional[str] = None,
    ) -> int:
        if target:
            self.checked.add(os.path.realpath(target))
            self.checked.add(target)
        return self.check_exit_code

    def record_check_executed(
        self,
        ws_root: str,
        target_path: str,
        passed: bool,
    ) -> None:
        self.checked.add(os.path.realpath(target_path))
        self.checked.add(target_path)

    def is_checked_since_modification(
        self,
        ws_root: str,
        target_path: str,
    ) -> bool:
        return (
            os.path.realpath(target_path) in self.checked or target_path in self.checked
        )


class WorkspaceCommandsImplTest(LifecycleTestCase):
    def setUp(self) -> None:
        super().setUp()
        experiments.clear_active_experiments()
        self._orig_experiment_env = os.environ.get("AUTOFAB_EXPERIMENT")
        os.environ.pop("AUTOFAB_EXPERIMENT", None)
        self.fake_roles = [
            role_registry.RoleDefinition(
                role_name="lib",
                guide_path="guides/lib.md",
                writable_file_patterns=["lib/*.py"],
                readonly_file_patterns=["low/*.pyi"],
                feedback_role_deps=["low", "lib"],
                src_pattern="lib/{unit_name}.py",
            ),
        ]
        self.fake_reg = FakeWorkspaceRegistry(self.fake_roles)
        self.fake_prov = FakeWorkspaceProvisioner(self.fake_reg)
        self.fake_sync = FakeWorkspaceSynchronizer()
        self.fake_work = FakeWorkspaceWorkManager()
        self.fake_pending = FakePendingManager()
        self.fake_sub = FakeSubmissionCoordinator()
        self.fake_attr = FakeAttributionCoordinator()
        self.fake_cov = FakeCoverageEvaluator()
        self.fake_check = FakeWorkspaceChecker()

        self.registry.register_instance(
            self.fake_reg,
            keys=[role_registry.WorkspaceRegistry],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_prov,
            keys=[provision.WorkspaceProvisioner],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_sync,
            keys=[sync.WorkspaceSynchronizer],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_work,
            keys=[work.WorkspaceWorkManager],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_pending,
            keys=[pending.WorkspacePendingManager],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_sub,
            keys=[submit.SubmissionCoordinator],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_attr,
            keys=[attribution.AttributionCoordinator],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_cov,
            keys=[coverage.CoverageEvaluator],
            tier="agent_session",
        )
        self.registry.register_instance(
            self.fake_check,
            keys=[check.WorkspaceChecker],
            tier="agent_session",
        )

        self.cmd_handler = commands_impl.WorkspaceCommandHandler()
        self.registry.register_instance(
            self.cmd_handler,
            keys=[
                commands.WorkspaceCommandHandler,
                commands_impl.WorkspaceCommandHandler,
            ],
            tier="agent_session",
        )
        self.phase_cm = enter_phase(agent_session.agent_session, registry=self.registry)
        self.phase_cm.__enter__()
        self.test_dir = tempfile.mkdtemp()
        self.old_cwd = os.getcwd()
        os.chdir(self.test_dir)
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLE_DESCRIPTOR),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump({"role_name": "lib", "dir_scope": "pkg", "parts_dir": "pkg"}, f)

    def tearDown(self) -> None:
        if hasattr(self, "_orig_experiment_env") and self._orig_experiment_env is not None:
            os.environ["AUTOFAB_EXPERIMENT"] = self._orig_experiment_env
        else:
            os.environ.pop("AUTOFAB_EXPERIMENT", None)
        experiments.clear_active_experiments()
        os.chdir(self.old_cwd)
        shutil.rmtree(self.test_dir, ignore_errors=True)
        self.phase_cm.__exit__(None, None, None)

    def test_run_get_work_clean(self) -> None:
        ret = self.cmd_handler.run_get_work(dir_scope="pkg")
        self.assertEqual(ret, 0)

    def test_run_submit(self) -> None:
        target_file = os.path.join(self.test_dir, "lib", "foo.py")
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        with open(target_file, "w") as f:
            f.write("# sample\n")
        self.fake_pending.pending = [target_file]

        # Rejected without no_verify when modified without running check_files
        ret_no_check = self.cmd_handler.run_submit(target_file, summary="test change")
        self.assertEqual(ret_no_check, 1)

        # Bypassed with no_verify=True
        ret = self.cmd_handler.run_submit(
            target_file, summary="test change", no_verify=True
        )
        self.assertEqual(ret, 0)
        self.assertNotIn(target_file, self.fake_pending.pending)

    def test_run_submit_verified_after_modification(self) -> None:
        target_file = os.path.join(self.test_dir, "lib", "foo.py")
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        with open(target_file, "w") as f:
            f.write("# sample\n")
        self.fake_pending.pending = [target_file]

        self.fake_check.record_check_executed(self.test_dir, target_file, passed=True)
        ret = self.cmd_handler.run_submit(target_file, summary="test change")
        self.assertEqual(ret, 0)
        self.assertNotIn(target_file, self.fake_pending.pending)

    def test_run_submit_unassigned_target_owned_by_role(self) -> None:
        target_file = os.path.join(self.test_dir, "lib", "bar.py")
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        with open(target_file, "w") as f:
            f.write("# sample bar\n")
        # Target not in pending work
        self.fake_pending.pending = [os.path.join(self.test_dir, "lib", "foo.py")]

        self.fake_check.record_check_executed(self.test_dir, target_file, passed=True)
        ret = self.cmd_handler.run_submit(target_file, summary="added bar")
        self.assertEqual(ret, 0)

    def test_run_blame(self) -> None:
        culprit = os.path.join(self.test_dir, "low", "foo.pyi")
        os.makedirs(os.path.dirname(culprit), exist_ok=True)
        with open(culprit, "w") as f:
            f.write("# spec\n")
        self.fake_pending.pending = [culprit]

        ret = self.cmd_handler.run_blame(culprit, "Contract mismatch error")
        self.assertEqual(ret, 0)
        # Blame is staged, pending target not yet cleared
        self.assertIn(culprit, self.fake_pending.pending)

        # Commit blame via submit
        ret_submit = self.cmd_handler.run_submit(culprit)
        self.assertEqual(ret_submit, 0)
        self.assertNotIn(culprit, self.fake_pending.pending)

        buf_path = os.path.join(self.test_dir, commands_impl.BLAME_BUFFER_FILE)
        self.assertTrue(os.path.isfile(buf_path))
        with open(buf_path, "r", encoding="utf-8") as f:
            entries = json.load(f)
        self.assertTrue(any(e.get("target") == culprit.lstrip("/") for e in entries))

    def test_run_blame_sanitizes_multiline_critique_and_emits_get_work_directive(
        self,
    ) -> None:
        culprit = os.path.join(self.test_dir, "low", "foo.pyi")
        os.makedirs(os.path.dirname(culprit), exist_ok=True)
        with open(culprit, "w") as f:
            f.write("# spec\n")
        self.fake_pending.pending = [culprit]

        import io
        from unittest.mock import patch

        with patch("sys.stdout", new_callable=io.StringIO) as mock_out:
            ret = self.cmd_handler.run_blame(
                culprit, "Line 1 critique.\nLine 2 critique details."
            )
            out = mock_out.getvalue()

        self.assertEqual(ret, 0)
        self.assertIn("[BLAME STAGED] Blame staged for", out)
        self.assertIn("Line 1 critique. Line 2 critique details.", out)

        with patch("sys.stdout", new_callable=io.StringIO) as mock_out_sub:
            ret_sub = self.cmd_handler.run_submit(culprit)
            out_sub = mock_out_sub.getvalue()

        self.assertEqual(ret_sub, 0)
        self.assertIn("[BLAME DELIVERED] Committed 1 blame item(s)", out_sub)
        self.assertIn("[ROUND CONCLUSION DIRECTIVE]", out_sub)
        buf_path = os.path.join(self.test_dir, commands_impl.BLAME_BUFFER_FILE)
        self.assertTrue(os.path.isfile(buf_path))
        with open(buf_path, "r", encoding="utf-8") as f:
            entries = json.load(f)
        self.assertTrue(
            any(
                "Line 1 critique. Line 2 critique details." in e.get("explanation", "")
                for e in entries
            )
        )

    def test_run_blame_clears_pending_library_target_when_pretense_blamed(self) -> None:
        r_def = role_registry.RoleDefinition(
            role_name="pretense_qa",
            guide_path="guides/pretense_qa.md",
            writable_file_patterns=[],
            readonly_file_patterns=[],
            feedback_role_deps=["lib"],
            star_feedback_role_deps=["pretense"],
            src_pattern="",
            audit_tag="PRETEST_QA_AUDIT",
        )
        self.fake_reg.roles.append(r_def)
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLE_DESCRIPTOR),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(
                {"role_name": "pretense_qa", "dir_scope": "pkg", "parts_dir": "pkg"},
                f,
            )

        lib_target = os.path.join(self.test_dir, "lib", "dag_engine_lite_impl.py")
        culprit = os.path.join(
            self.test_dir, "pretense", "dag_engine_lite_impl_pretense.py"
        )
        os.makedirs(os.path.dirname(lib_target), exist_ok=True)
        os.makedirs(os.path.dirname(culprit), exist_ok=True)
        with open(lib_target, "w") as f:
            f.write("# lib code\n")
        with open(culprit, "w") as f:
            f.write("# pretense suite\n")

        # Auditor has lib_target in pending work
        self.fake_pending.pending = [lib_target]

        ret = self.cmd_handler.run_blame(culprit, "Recursion in pretense aggregate")
        self.assertEqual(ret, 0)
        self.assertIn(lib_target, self.fake_pending.pending)

        ret_sub = self.cmd_handler.run_submit(lib_target)
        self.assertEqual(ret_sub, 0)
        # lib_target must be cleared from pending work
        self.assertNotIn(lib_target, self.fake_pending.pending)
        self.assertEqual(self.fake_pending.pending, [])

    def test_run_blame_clears_single_pending_target_on_cross_unit_blame(self) -> None:
        my_target = os.path.join(self.test_dir, "lib", "my_unit.py")
        culprit = os.path.join(self.test_dir, "lib", "external_dep.py")
        os.makedirs(os.path.dirname(my_target), exist_ok=True)
        os.makedirs(os.path.dirname(culprit), exist_ok=True)
        with open(my_target, "w") as f:
            f.write("# unit\n")
        with open(culprit, "w") as f:
            f.write("# dep\n")

        # Worker or auditor has single pending target
        self.fake_pending.pending = [my_target]
        self.fake_check.record_check_executed(self.test_dir, my_target, passed=False)

        ret = self.cmd_handler.run_blame(culprit, "External dependency defect")
        self.assertEqual(ret, 0)
        self.assertIn(my_target, self.fake_pending.pending)

        ret_sub = self.cmd_handler.run_submit(my_target)
        self.assertEqual(ret_sub, 0)
        # my_target must be resolved because exactly one pending target was being worked on
        self.assertNotIn(my_target, self.fake_pending.pending)
        self.assertEqual(self.fake_pending.pending, [])

    def test_run_blame_gated_when_workspace_modified(self) -> None:
        culprit = os.path.join(self.test_dir, "low", "foo.pyi")
        os.makedirs(os.path.dirname(culprit), exist_ok=True)
        with open(culprit, "w") as f:
            f.write("# spec\n")

        my_target = os.path.join(self.test_dir, "lib", "foo.py")
        os.makedirs(os.path.dirname(my_target), exist_ok=True)
        with open(my_target, "w") as f:
            f.write("# modified code\n")
        self.fake_pending.pending = [culprit, my_target]

        # Rejects blame while local modified target has not been checked
        ret_blocked = self.cmd_handler.run_blame(culprit, "Contract mismatch error")
        self.assertEqual(ret_blocked, 1)

        # After check_files is run on local target, blame succeeds
        self.fake_check.record_check_executed(self.test_dir, my_target, passed=False)
        ret_ok = self.cmd_handler.run_blame(culprit, "Contract mismatch error")
        self.assertEqual(ret_ok, 0)

    def test_run_fail(self) -> None:
        target_file = os.path.join(self.test_dir, "lib", "foo.py")
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        with open(target_file, "w") as f:
            f.write("# sample\n")
        self.fake_pending.pending = [target_file]

        # Rejects fail when modified without running check_files
        ret_blocked = self.cmd_handler.run_fail(
            target_file, reason="Verification error"
        )
        self.assertEqual(ret_blocked, 1)

        # Once checked via check_files, fail succeeds
        self.fake_check.record_check_executed(self.test_dir, target_file, passed=False)
        ret = self.cmd_handler.run_fail(target_file, reason="Verification error")
        self.assertEqual(ret, 0)
        self.assertNotIn(target_file, self.fake_pending.pending)

    def test_run_coverage(self) -> None:
        ret = self.cmd_handler.run_coverage(target="lib/foo.py")
        self.assertEqual(ret, 0)

    def test_run_commission(self) -> None:
        ret = self.cmd_handler.run_commission(role_name="lib", dir_scope="pkg")
        self.assertEqual(ret, 0)
        self.assertEqual(len(self.fake_prov.commissioned), 1)

    def test_run_blame_validates_coverage_deficit_spans(self) -> None:
        import io
        from unittest.mock import patch

        role_desc_path = os.path.join(self.test_dir, ".autofab_role.json")
        with open(role_desc_path, "w", encoding="utf-8") as f:
            json.dump({"role_name": "coverage"}, f)

        cov_status_path = os.path.join(self.test_dir, ".coverage_spans.json")
        with open(cov_status_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "all_lib_pragma_required": True,
                    "has_test_owned_spans": False,
                    "missing_spans": [[20, 22]],
                },
                f,
            )

        test_culprit = os.path.join(self.test_dir, "tests", "alpha_test.py")
        lib_culprit = os.path.join(self.test_dir, "lib", "alpha.py")
        os.makedirs(os.path.dirname(test_culprit), exist_ok=True)
        os.makedirs(os.path.dirname(lib_culprit), exist_ok=True)
        with open(test_culprit, "w") as f:
            f.write("# test\n")
        with open(lib_culprit, "w") as f:
            f.write("# lib\n")

        # 1. Blaming test file when all open spans are LIB-PRAGMA-REQUIRED must be refused
        with patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            ret_test = self.cmd_handler.run_blame(test_culprit, "Missing error test")
            err_out = mock_err.getvalue()
        self.assertEqual(ret_test, 1)
        self.assertIn("misattribution: no test-owned spans in this deficit", err_out)

        # 2. Blaming lib file for pragma annotation succeeds
        ret_lib = self.cmd_handler.run_blame(
            lib_culprit, "Precondition error branch unreachable under contract"
        )
        self.assertEqual(ret_lib, 0)
        ret_sub = self.cmd_handler.run_submit(lib_culprit)
        self.assertEqual(ret_sub, 0)

        # 3. Repeating identical blame against identical unyielding span set must be refused
        with patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            ret_repeat = self.cmd_handler.run_blame(
                lib_culprit, "Repeated blame on same spans"
            )
            err_repeat = mock_err.getvalue()
        self.assertEqual(ret_repeat, 1)
        self.assertIn(
            "repeating identical blame against the same uncovered span set is prohibited",
            err_repeat,
        )

    def test_run_reject(self) -> None:
        target = os.path.join(self.test_dir, "lib", "my_lib.py")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(
                "# --- AUTOFAB METADATA ---\n# FEEDBACK:\n# - [from qa] Bad argument validation\n# --- END AUTOFAB METADATA ---\ndef foo():\n    return 42\n"
            )

        self.fake_pending.pending = [target]

        # 1. Empty reason rejected
        ret_empty = self.cmd_handler.run_reject(target, "   ")
        self.assertEqual(ret_empty, 1)

        # 2. Missing target rejected
        ret_missing = self.cmd_handler.run_reject("nonexistent.py", "Already compliant")
        self.assertEqual(ret_missing, 1)

        # 3. Modified file rejected
        from unittest.mock import patch

        with patch.object(src_metadata, "is_code_modified", return_value=True):
            ret_mod = self.cmd_handler.run_reject(target, "Already compliant")
            self.assertEqual(ret_mod, 1)

        # 4. Target without feedback rejected
        clean_target = os.path.join(self.test_dir, "lib", "clean_lib.py")
        with open(clean_target, "w", encoding="utf-8") as f:
            f.write(
                "# --- AUTOFAB METADATA ---\n# --- END AUTOFAB METADATA ---\ndef bar():\n    return 0\n"
            )
        with patch.object(src_metadata, "is_code_modified", return_value=False):
            ret_nofb = self.cmd_handler.run_reject(clean_target, "Already compliant")
            self.assertEqual(ret_nofb, 1)

        # 5. Successful rejection on unmodified file with feedback
        with patch.object(src_metadata, "is_code_modified", return_value=False):
            ret_ok = self.cmd_handler.run_reject(
                target, "Specification in low/foo.pyi permits 42"
            )
            self.assertEqual(ret_ok, 0)

        # Feedback block scrubbed from file
        with open(target, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn("FEEDBACK:", content)
        self.assertNotIn("Bad argument validation", content)

        # Pending cleared
        self.assertNotIn(target, self.fake_pending.pending)

        # Rejection recorded in buffer
        buf_path = os.path.join(self.test_dir, commands_impl.BLAME_BUFFER_FILE)
        self.assertTrue(os.path.isfile(buf_path))
        with open(buf_path, "r", encoding="utf-8") as f:
            entries = json.load(f)
        self.assertTrue(
            any(
                "[REJECTED] Specification in low/foo.pyi permits 42"
                in e.get("explanation", "")
                for e in entries
            )
        )

    def test_auditor_submit_requires_blame(self) -> None:
        r_def = role_registry.RoleDefinition(
            role_name="qa",
            guide_path="guides/qa.md",
            writable_file_patterns=[],
            readonly_file_patterns=[],
            feedback_role_deps=["lib", "test"],
            src_pattern="",
            audit_tag="QA_AUDIT",
        )
        self.fake_reg.roles.append(r_def)
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLE_DESCRIPTOR),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(
                {"role_name": "qa", "dir_scope": "pkg", "parts_dir": "pkg"},
                f,
            )

        target = os.path.join(self.test_dir, "lib", "my_lib.py")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w") as f:
            f.write("# lib code\n")
        self.fake_pending.pending = [target]
        self.fake_check.check_exit_code = 1

        # Auditor submit without preceding blame fails
        ret_no_blame = self.cmd_handler.run_submit(target)
        self.assertEqual(ret_no_blame, 1)

        # Stage blame
        ret_blame = self.cmd_handler.run_blame(target, "Postcondition failure")
        self.assertEqual(ret_blame, 0)

        # Auditor submit with staged blame succeeds
        ret_submit = self.cmd_handler.run_submit(target)
        self.assertEqual(ret_submit, 0)
        self.assertNotIn(target, self.fake_pending.pending)

    def test_structured_blame_valid_stages_successfully(self) -> None:
        experiments.set_active_experiments("structured_blame")
        try:
            target = os.path.join(self.test_dir, "lib", "my_lib.py")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w") as f:
                f.write("# lib\n")

            valid_critique = (
                "[slug:valid.contract.slug] [viol:post.wrong_return] "
                "Facet: embedded operator whitespace Witness: input='>= 1.0.0'"
            )
            ret = self.cmd_handler.run_blame(target, valid_critique)
            self.assertEqual(ret, 0)
            staged = commands_impl._load_staged_blames(self.test_dir)
            self.assertEqual(len(staged), 1)
            self.assertIn("Facet: embedded operator whitespace", staged[0]["critique"])
        finally:
            experiments.clear_active_experiments()

    def test_structured_blame_comma_spans_and_bracketed_list_witness(self) -> None:
        experiments.set_active_experiments("structured_blame")
        try:
            target = os.path.join(self.test_dir, "lib", "my_lib.py")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w") as f:
                f.write("\n" * 40)

            critique = (
                "[slug:valid.contract.slug] [viol:cov.missing_branch] "
                "Facet: dynamic readiness seeding "
                "[Lines: 10-12, 20-22] "
                "[Witness: ready_before_call=[]] "
                "[Steps: register_node('n1'), start_election('n1')]"
            )
            ret = self.cmd_handler.run_blame(target, critique)
            self.assertEqual(ret, 0)
            staged = commands_impl._load_staged_blames(self.test_dir)
            self.assertEqual(len(staged), 1)
            self.assertIn("Lines: 10-12, 20-22", staged[0]["critique"])
            self.assertIn("Witness: ready_before_call=[]", staged[0]["critique"])
            self.assertIn("Steps: register_node('n1'), start_election('n1')", staged[0]["critique"])
        finally:
            experiments.clear_active_experiments()

    def test_structured_blame_unstructured_rejected(self) -> None:
        experiments.set_active_experiments("structured_blame")
        try:
            target = os.path.join(self.test_dir, "lib", "my_lib.py")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w") as f:
                f.write("# lib\n")

            ret = self.cmd_handler.run_blame(
                target, "Free-form prose critique without slug or facet"
            )
            self.assertEqual(ret, 1)
            staged = commands_impl._load_staged_blames(self.test_dir)
            self.assertEqual(len(staged), 0)
        finally:
            experiments.clear_active_experiments()

    def test_structured_blame_forbidden_verb_rejected(self) -> None:
        experiments.set_active_experiments("structured_blame")
        try:
            target = os.path.join(self.test_dir, "lib", "my_lib.py")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w") as f:
                f.write("# lib\n")

            critique_with_verb = (
                "[slug:valid.contract.slug] [viol:post.wrong_return] "
                "Facet: fix the return value Witness: val=1"
            )
            ret = self.cmd_handler.run_blame(target, critique_with_verb)
            self.assertEqual(ret, 1)
            staged = commands_impl._load_staged_blames(self.test_dir)
            self.assertEqual(len(staged), 0)
        finally:
            experiments.clear_active_experiments()

    def test_blame_embargo_and_anti_pruning_gate_unconditional(self) -> None:
        """Unconditional embargo blocks foreign .py / private _helper leaks and ungrounded dead-code pruning."""
        lib_target = os.path.join(self.test_dir, "lib", "my_lib.py")
        os.makedirs(os.path.dirname(lib_target), exist_ok=True)
        with open(lib_target, "w") as f:
            f.write("# lib\n")

        test_target = os.path.join(self.test_dir, "tests", "my_lib_test.py")
        os.makedirs(os.path.dirname(test_target), exist_ok=True)
        with open(test_target, "w") as f:
            f.write("# test\n")

        # 1. Foreign .py file citation rejected
        self.assertEqual(
            self.cmd_handler.run_blame(
                lib_target, "See failure in my_lib_test.py line 10."
            ),
            1,
        )
        # 2. Private helper leak into test/pretense rejected
        self.assertEqual(
            self.cmd_handler.run_blame(
                test_target, "Fails in _check_bare_partial when empty."
            ),
            1,
        )
        # 3. Ungrounded dead-code / pruning critique on lib rejected
        self.assertEqual(
            self.cmd_handler.run_blame(
                lib_target, "Delete validation check because it is dead code."
            ),
            1,
        )
        # 4. Grounded unreachable branch critique on lib accepted
        self.assertEqual(
            self.cmd_handler.run_blame(
                lib_target,
                "Branch is provably unreachable under low/*.pyi invariants; wrap with unreachable().",
            ),
            0,
        )


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T11:00:00Z
# LAST_CHANGED: 2026-11-07T10:20:00Z
# CHANGE: Test reject command, blame staging, and auditor submit blame requirement
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

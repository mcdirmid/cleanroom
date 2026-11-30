"""Unit tests for provision_impl."""

import json
import os
import stat
import sys
import tempfile
from typing import Any, Optional, Sequence
import unittest
import zipfile
from support.lib.lifecycle import LifecycleTestCase, enter_phase
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.workspace.lib import (
    provision,
    provision_impl,
    role_registry,
    roles,
    scaffold,
    stub,
)
from support.lib import app_info


class FakeWorkspaceRegistry:
    """Test double implementing the declared WorkspaceRegistry interface."""

    tier = agent_session.agent_session

    def __init__(self, roles) -> None:
        self.roles = list(roles)
        self.recorded: list[role_registry.WorkspaceDescriptor] = []

    def discover_repository_root(self, start_dir=None) -> str:
        return start_dir or os.getcwd()

    def resolve_role_definition(
        self, role_name_or_address, repo_root=None, dir_scope=None
    ) -> role_registry.RoleDefinition:
        name = str(role_name_or_address).split(":")[-1].split("#")[0].strip().lower()
        for role in self.roles:
            if role.role_name == name:
                return role
        if not name and len(self.roles) == 1:
            return self.roles[0]
        raise KeyError(f"Role not found: {role_name_or_address}")

    def list_roles(self, repo_root=None, dir_scope=None):
        return list(self.roles)

    def compute_workspace_dir(
        self, role_name, dir_scope, repo_root=None, custom_dest=None, component_type=None
    ) -> str:
        if custom_dest:
            return custom_dest
        raw = f"{role_name}_{component_type}_{dir_scope}" if component_type else f"{role_name}_{dir_scope}"
        folder = raw.replace('/', '_').replace(':', '_')
        return os.path.join(
            repo_root or os.getcwd(), app_info.DEFAULT_ROLE_WORKSPACES_CONTAINER, folder
        )

    def record_workspace(self, descriptor, repo_root=None) -> None:
        self.recorded.append(descriptor)

    def unregister_workspace(self, workspace_dir, repo_root=None) -> bool:
        before = len(self.recorded)
        self.recorded = [d for d in self.recorded if d.workspace_dir != workspace_dir]
        return len(self.recorded) != before

    def load_active_workspaces(self, repo_root=None):
        return list(self.recorded)


class FakeWorkspaceStubSynthesizer:
    """Test double for WorkspaceStubSynthesizer."""

    tier = agent_session.agent_session

    def generate_readonly_test_stub(
        self, pyi_path, stem, out_path, dep_dir="", part_map=None
    ) -> None:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(
                f"# {app_info.get_stub_marker()} (READ-ONLY)\nraise NotImplementedError()\n"
            )
        try:
            os.chmod(out_path, 0o444)
        except OSError:
            pass

    def sync_all_stub_deps(
        self, workspace_dir, main_root, role_def, dir_scope="staging"
    ) -> int:
        synced = 0
        if not role_def.stub_role_deps:
            return 0
        scope_d = os.path.join(main_root, dir_scope) if dir_scope else main_root
        for root, _, files in os.walk(scope_d):
            for f in files:
                if f.endswith(".py") and f != "__init__.py":
                    rel = os.path.relpath(os.path.join(root, f), scope_d)
                    if self.is_stub_dep_file(rel, role_def, main_root):
                        dst = (
                            os.path.join(workspace_dir, dir_scope, rel)
                            if dir_scope
                            else os.path.join(workspace_dir, rel)
                        )
                        self.generate_readonly_test_stub(
                            None, os.path.splitext(f)[0], dst
                        )
                        synced += 1
        return synced

    def is_stub_dep_file(self, rel_path, role_def, repo_root=None) -> bool:
        if not role_def.stub_role_deps:
            return False
        if os.path.basename(rel_path) == "__init__.py":
            return False
        return "lib" in rel_path.split(os.sep) or "lib/" in rel_path

    def is_valid_test_stub(self, file_path: str) -> bool:
        if not os.path.isfile(file_path):
            return False
        with open(file_path, "r", encoding="utf-8") as f:
            return app_info.is_stub(f.read())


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
        readonly_file_patterns=[
            "low/*.pyi",
            "**/low/*.pyi",
            "*.toml",
            "**/*.toml",
        ],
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


class FakeWorkspaceScaffolder:
    tier = agent_session.agent_session

    def deploy_runner_zipapps(
        self,
        bin_dir: str,
        role_def: Optional[role_registry.RoleDefinition] = None,
        can_blame: bool = True,
    ) -> None:
        os.makedirs(bin_dir, exist_ok=True)
        if role_def is not None:
            can_blame = bool(
                role_def.feedback_role_deps
                or role_def.audit_tag
                or not role_def.writable_file_patterns
            )
        tools = ["get_work", "check_files", "submit", "fail"]
        if role_def is None or bool(role_def.writable_file_patterns):
            tools.extend(["revert", "checkpoint"])
        if can_blame:
            tools.append("blame")
        for tool in tools:
            p = os.path.join(bin_dir, tool)
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("__main__.py", "#!/usr/bin/env python3\n")
                zf.writestr(
                    app_info.DEFAULT_ROLES_FILE,
                    "[roles.qa]\nname = 'qa'\naudit_tag = 'QA_AUDIT'\n",
                )
            os.chmod(p, 0o755)

    def write_role_metadata(
        self,
        workspace_dir: str,
        role_name: str,
        dir_scope: str,
        repo_root: Optional[str] = None,
        model: Optional[str] = None,
        batch_size: Optional[int] = None,
        max_feedback_chars: Optional[int] = None,
        fused_roles: Optional[Sequence[str]] = None,
        common_spec_roles: Optional[Sequence[str]] = None,
        main_dir_scope: Optional[str] = None,
        component_type: Optional[str] = None,
    ) -> None:
        role_cfg = os.path.join(workspace_dir, app_info.DEFAULT_ROLE_DESCRIPTOR)
        data: dict[str, Any] = {
            "role": role_name,
            "role_name": role_name,
            "parts_dir": dir_scope,
            "dir_scope": dir_scope,
        }
        if main_dir_scope:
            data["main_dir_scope"] = main_dir_scope
        if component_type:
            data["component_type"] = component_type
        if model:
            data["model"] = model
        if batch_size is not None:
            data["batch_size"] = batch_size
        if max_feedback_chars is not None:
            data["max_feedback_chars"] = max_feedback_chars
        if fused_roles:
            data["fused_roles"] = list(fused_roles)
        if common_spec_roles:
            data["common_spec_roles"] = list(common_spec_roles)
        with open(role_cfg, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2))

    def write_role_agents_guide(
        self,
        workspace_dir: str,
        role_def: role_registry.RoleDefinition,
        dir_scope: str,
    ) -> None:
        agents_md = os.path.join(workspace_dir, "AGENTS.md")
        content = (
            "## Contamination Tripwire (Poison Pill)\n"
            "CRITICAL CONTAMINATION: I read a file outside my assigned role workspace\n"
            "## In-Workspace Execution & Permitted Commands\n"
            "## Workspace Undo & Checkpoint Architecture\n"
            f"## Mandatory {app_info.APP_TITLE} Workflow Binaries\n"
            "bin/fail\n"
            "bin/revert\n"
            "bin/checkpoint\n"
            "## Acting on Blame & Feedback\n"
            "## Unresolvable Impasse & Failure Protocol\n"
        )
        if role_def.audit_tag:
            content += (
                "## Delivering Blame & Feedback (Auditor Role Requirements)\n"
                "# CHANGE:\n"
                "NEVER recycle identical blame critiques\n"
            )
        with open(agents_md, "w", encoding="utf-8") as f:
            f.write(content)

    def create_missing_target_skeletons(
        self,
        workspace_dir: str,
        repo_root: str,
        dir_scope: str,
        role_def: Any,
        component_type: Optional[str] = None,
    ) -> list[str]:
        return []

    def write_file_with_permissions(
        self,
        dst: str,
        content: str,
        readonly: bool = False,
        executable: bool = False,
    ) -> None:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            try:
                os.chmod(dst, 0o644)
            except OSError:
                pass
        with open(dst, "w", encoding="utf-8") as f:
            f.write(content)
        mode = 0o444 if readonly else 0o644
        if executable:
            mode |= 0o111
        try:
            os.chmod(dst, mode)
        except OSError:
            pass


class WorkspaceProvisionImplTest(LifecycleTestCase):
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
        self.stub_synth = FakeWorkspaceStubSynthesizer()
        self.registry.register_instance(
            self.stub_synth,
            keys=[
                stub.WorkspaceStubSynthesizer,
            ],
            tier=agent_session.agent_session,
        )
        self.scaffolder = FakeWorkspaceScaffolder()
        self.registry.register_instance(
            self.scaffolder,
            keys=[
                scaffold.WorkspaceScaffolder,
            ],
            tier=agent_session.agent_session,
        )
        self.provisioner = provision_impl.WorkspaceProvisioner()
        self.registry.register_instance(
            self.provisioner,
            keys=[
                provision.WorkspaceProvisioner,
                provision_impl.WorkspaceProvisioner,
            ],
            tier=agent_session.agent_session,
        )
        self.phase_cm = enter_phase(agent_session.agent_session, registry=self.registry)
        self.phase_cm.__enter__()

    def tearDown(self) -> None:
        self.phase_cm.__exit__(None, None, None)

    def test_commission(self) -> None:
        with tempfile.TemporaryDirectory() as repo_root:
            scope_dir = os.path.join(repo_root, "test_scope", "lib")
            os.makedirs(scope_dir, exist_ok=True)
            target_f = os.path.join(scope_dir, "sample.py")
            with open(target_f, "w", encoding="utf-8") as f:
                f.write("# sample target\n")

            low_dir = os.path.join(repo_root, "test_scope", "low")
            os.makedirs(low_dir, exist_ok=True)
            contract_f = os.path.join(low_dir, "sample.pyi")
            with open(contract_f, "w", encoding="utf-8") as f:
                f.write("# sample contract\n")

            support_lib_dir = os.path.join(repo_root, "test_scope", "support", "lib")
            os.makedirs(support_lib_dir, exist_ok=True)
            with open(
                os.path.join(support_lib_dir, "lifecycle.py"), "w", encoding="utf-8"
            ) as f:
                f.write("class LifecycleRegistry:\n    pass\n")
            with open(
                os.path.join(support_lib_dir, "build_lint_common.py"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("# oracle AST parser\n")
            with open(
                os.path.join(support_lib_dir, "test_lint.py"), "w", encoding="utf-8"
            ) as f:
                f.write("# oracle test linter\n")

            guides_d = os.path.join(repo_root, "test_scope", "guides")
            os.makedirs(guides_d, exist_ok=True)
            with open(os.path.join(guides_d, "qa.md"), "w", encoding="utf-8") as f:
                f.write("# qa guide\n")
            tmpl_d = os.path.join(repo_root, "test_scope", "templates")
            os.makedirs(tmpl_d, exist_ok=True)
            with open(os.path.join(tmpl_d, "tmpl.md"), "w", encoding="utf-8") as f:
                f.write("# tmpl\n")

            parts_d = os.path.join(repo_root, "test_scope", "parts")
            os.makedirs(parts_d, exist_ok=True)
            with open(
                os.path.join(parts_d, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(f'methodology = "{app_info.DEFAULT_ROLES_FILE}"\n')

            # Project configurations and legacy Bazel files in repo root
            with open(
                os.path.join(repo_root, ".python-version"), "w", encoding="utf-8"
            ) as f:
                f.write("3.12.0\n")
            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\nreadme = 'README.md'\n")
            with open(
                os.path.join(repo_root, app_info.DEFAULT_ROLES_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(
                    "[methodology]\nname = 'python'\n\n"
                    "[roles.low]\nname = 'low'\nsrc_pattern = '{unit_dir}/low/{unit_name}.pyi'\n\n"
                    "[roles.lib]\nname = 'lib'\nsrc_pattern = '{unit_dir}/lib/{unit_name}.py'\n"
                    "star_role_deps = ['low']\n\n"
                    "[roles.qa]\nname = 'qa'\naudit_tag = 'QA_AUDIT'\nguide_path = 'guides/qa.md'\n"
                )
            with open(os.path.join(repo_root, "notes.txt"), "w", encoding="utf-8") as f:
                f.write("# notes\n")
            with open(
                os.path.join(repo_root, "pyrightconfig.json"), "w", encoding="utf-8"
            ) as f:
                f.write("{}\n")

            # Unbound consumer directory at repo root must NOT be copied into role workspace
            unbound_dir = os.path.join(repo_root, "unbound_consumer", "parts")
            os.makedirs(unbound_dir, exist_ok=True)
            with open(
                os.path.join(repo_root, "unbound_consumer", "pyproject.toml"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("[project]\nname = 'unbound'\n")
            with open(
                os.path.join(unbound_dir, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(f'methodology = "{app_info.DEFAULT_ROLES_FILE}"\n')

            desc = self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
            )

            ws_dir = desc.workspace_dir
            self.assertTrue(os.path.isdir(ws_dir))
            bin_dir = os.path.join(ws_dir, "bin")
            self.assertTrue(os.path.isdir(bin_dir))
            for tool in ("get_work", "check_files", "submit", "fail"):
                tool_p = os.path.join(bin_dir, tool)
                self.assertTrue(os.path.isfile(tool_p))
                mode = stat.S_IMODE(os.stat(tool_p).st_mode)
                self.assertEqual(mode & 0o755, 0o755)
            self.assertFalse(os.path.isfile(os.path.join(bin_dir, "blame")))
            self.assertFalse(os.path.isfile(os.path.join(bin_dir, "coverage")))

            desc_qa = self.provisioner.commission(
                role_name="qa",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            bin_dir_qa = os.path.join(desc_qa.workspace_dir, "bin")
            self.assertTrue(os.path.isfile(os.path.join(bin_dir_qa, "blame")))

            role_cfg = os.path.join(ws_dir, app_info.DEFAULT_ROLE_DESCRIPTOR)
            self.assertTrue(os.path.isfile(role_cfg))
            with open(role_cfg, "r", encoding="utf-8") as f:
                cfg_data = json.load(f)
            self.assertNotIn("main_workspace_root", cfg_data)
            self.assertNotIn("repo_root", cfg_data)
            agents_md = os.path.join(ws_dir, "AGENTS.md")
            self.assertTrue(os.path.isfile(agents_md))
            with open(agents_md, "r", encoding="utf-8") as f:
                agents_text = f.read()
            self.assertNotIn("main_workspace_root", agents_text)
            self.assertIn("## Contamination Tripwire (Poison Pill)", agents_text)
            self.assertIn(
                "CRITICAL CONTAMINATION: I read a file outside my assigned role workspace",
                agents_text,
            )
            self.assertIn("## In-Workspace Execution & Permitted Commands", agents_text)
            self.assertIn("## Workspace Undo & Checkpoint Architecture", agents_text)
            self.assertIn(
                f"## Mandatory {app_info.APP_TITLE} Workflow Binaries", agents_text
            )
            self.assertIn("bin/fail", agents_text)
            self.assertIn("bin/revert", agents_text)
            self.assertIn("bin/checkpoint", agents_text)
            self.assertIn("## Acting on Blame & Feedback", agents_text)
            self.assertIn("## Unresolvable Impasse & Failure Protocol", agents_text)

            qa_desc = self.provisioner.commission(
                role_name="qa",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            qa_agents_md = os.path.join(qa_desc.workspace_dir, "AGENTS.md")
            self.assertTrue(os.path.isfile(qa_agents_md))
            with open(qa_agents_md, "r", encoding="utf-8") as f:
                qa_agents_text = f.read()
            self.assertIn(
                "## Delivering Blame & Feedback (Auditor Role Requirements)",
                qa_agents_text,
            )
            self.assertIn("# CHANGE:", qa_agents_text)
            self.assertIn("NEVER recycle identical blame critiques", qa_agents_text)

            # Decoupled project configurations copied as read-only, but role definitions manifest stripped from workspace root
            ws_pyver = os.path.join(ws_dir, ".python-version")
            self.assertTrue(os.path.isfile(ws_pyver))
            ws_pyproj = os.path.join(ws_dir, "pyproject.toml")
            self.assertTrue(os.path.isfile(ws_pyproj))
            self.assertEqual(stat.S_IMODE(os.stat(ws_pyproj).st_mode) & 0o444, 0o444)
            with open(ws_pyproj, "r", encoding="utf-8") as f:
                self.assertNotIn("readme =", f.read())
            ws_roles = os.path.join(ws_dir, app_info.DEFAULT_ROLES_FILE)
            self.assertFalse(os.path.exists(ws_roles))
            ws_parts_cfg = os.path.join(
                ws_dir, "test_scope", "parts", app_info.DEFAULT_CONFIG_FILE
            )
            self.assertTrue(os.path.isfile(ws_parts_cfg))
            self.assertEqual(stat.S_IMODE(os.stat(ws_parts_cfg).st_mode) & 0o444, 0o444)

            # Support libraries: promoted to workspace root, compiled .pyc bytecode provisioned, raw .py and linters/runners excluded
            ws_support = os.path.join(ws_dir, "support", "lib")
            self.assertTrue(os.path.isfile(os.path.join(ws_support, "lifecycle.pyc")))
            self.assertFalse(os.path.exists(os.path.join(ws_support, "lifecycle.py")))
            self.assertFalse(
                os.path.exists(os.path.join(ws_support, "build_lint_common.py"))
            )
            self.assertFalse(os.path.exists(os.path.join(ws_support, "test_lint.py")))

            # Minimal hermetic workspace: templates are NEVER copied to workspace root
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "templates")))

            # Selective single-guide provisioning: qa workspace has qa.md, lib workspace does not
            self.assertTrue(
                os.path.isfile(os.path.join(qa_desc.workspace_dir, "guides", "qa.md"))
            )
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "guides", "qa.md")))

            # Verify standard python import without PYTHONPATH
            import subprocess

            res = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from support.lib.lifecycle import LifecycleRegistry; print('OK')",
                ],
                cwd=ws_dir,
                capture_output=True,
                text=True,
                env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
            )
            self.assertEqual(res.returncode, 0)
            self.assertIn("OK", res.stdout)

            # Local git repository initialized with committer and initial snapshot
            self.assertTrue(os.path.isdir(os.path.join(ws_dir, ".git")))
            self.assertTrue(os.path.isfile(os.path.join(ws_dir, ".gitignore")))
            git_status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ws_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(git_status.returncode, 0)
            self.assertEqual(git_status.stdout.strip(), "")
            git_log = subprocess.run(
                ["git", "log", "-1", "--format=%s"],
                cwd=ws_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(git_log.returncode, 0)
            self.assertEqual(git_log.stdout.strip(), "Initial workspace snapshot")

            # Non-system files must NOT be copied into role workspace
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "notes.txt")))
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "pyrightconfig.json")))
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "unbound_consumer")))

            ws_contract = os.path.join(ws_dir, "test_scope", "low", "sample.pyi")
            self.assertTrue(os.path.isfile(ws_contract))
            contract_mode = stat.S_IMODE(os.stat(ws_contract).st_mode)
            self.assertEqual(contract_mode & 0o444, 0o444)

    def test_commission_synthesizes_stub_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as repo_root:
            part_dir = os.path.join(repo_root, "scope", "parts", "sample")
            os.makedirs(os.path.join(part_dir, "low"), exist_ok=True)
            os.makedirs(os.path.join(part_dir, "lib"), exist_ok=True)

            spec_f = os.path.join(part_dir, "low", "config.pyi")
            with open(spec_f, "w", encoding="utf-8") as f:
                f.write("def get_config() -> str: ...\n")

            real_f = os.path.join(part_dir, "lib", "config.py")
            with open(real_f, "w", encoding="utf-8") as f:
                f.write(
                    "def get_config() -> str:\n    return 'secret_implementation'\n"
                )

            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\nreadme = 'README.md'\n")
            with open(
                os.path.join(repo_root, app_info.DEFAULT_ROLES_FILE),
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

            desc = self.provisioner.commission(
                role_name="test",
                dir_scope="scope",
                repo_root=repo_root,
            )

            ws_stub = os.path.join(
                desc.workspace_dir, "scope", "parts", "sample", "lib", "config.py"
            )
            self.assertTrue(os.path.isfile(ws_stub))
            with open(ws_stub, "r", encoding="utf-8") as f:
                stub_content = f.read()
            self.assertIn(app_info.get_stub_marker(), stub_content)
            self.assertIn("NotImplementedError", stub_content)
            self.assertNotIn("secret_implementation", stub_content)
            mode = os.stat(ws_stub).st_mode
            self.assertFalse(bool(mode & stat.S_IWUSR))

    def test_commission_with_reset_and_model(self) -> None:
        with tempfile.TemporaryDirectory() as repo_root:
            scope_dir = os.path.join(repo_root, "test_scope", "lib")
            os.makedirs(scope_dir, exist_ok=True)
            with open(os.path.join(scope_dir, "sample.py"), "w", encoding="utf-8") as f:
                f.write("# sample target\n")

            with open(
                os.path.join(repo_root, app_info.DEFAULT_ROLES_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(
                    "[roles.lib]\nname = 'lib'\nsrc_pattern = '{unit_dir}/lib/{unit_name}.py'\n"
                )
            with open(
                os.path.join(repo_root, "model_configs.toml"), "w", encoding="utf-8"
            ) as f:
                f.write(
                    'default = "deepseek-v41-flash"\n\n'
                    "[models.deepseek-v41-flash]\n"
                    'model = "deepseek-v41-flash"\n'
                    "batch_size = 3\n"
                    "max_feedback_chars = 300\n"
                )

            desc = self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
                model="deepseek-v41-flash",
            )
            ws_dir = desc.workspace_dir
            role_cfg = os.path.join(ws_dir, app_info.DEFAULT_ROLE_DESCRIPTOR)
            with open(role_cfg, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            self.assertEqual(cfg.get("model"), "deepseek-v41-flash")
            self.assertEqual(cfg.get("batch_size"), 3)
            self.assertEqual(cfg.get("max_feedback_chars"), 300)
            self.assertNotIn("main_workspace_root", cfg)
            self.assertNotIn("repo_root", cfg)

            pending_file = os.path.join(ws_dir, app_info.DEFAULT_PENDING_WORK_FILE)
            with open(pending_file, "w", encoding="utf-8") as f:
                json.dump({"targets": ["stale_target.py"]}, f)
            blame_buf = os.path.join(ws_dir, app_info.DEFAULT_BLAME_BUFFER_FILE)
            with open(blame_buf, "w", encoding="utf-8") as f:
                json.dump([{"stale": True}], f)
            turn_log = os.path.join(ws_dir, f".{app_info.APP_NAME}_turn_123.log")
            with open(turn_log, "w", encoding="utf-8") as f:
                f.write("old log\n")

            self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
                reset=True,
                model="deepseek-v41-flash",
            )
            self.assertFalse(os.path.exists(pending_file))
            self.assertFalse(os.path.exists(blame_buf))
            self.assertFalse(os.path.exists(turn_log))

    def test_commission_projects_metadata_for_writable_and_readonly_files(self) -> None:
        with tempfile.TemporaryDirectory() as repo_root:
            scope_dir = os.path.join(repo_root, "test_scope")
            parts_lib = os.path.join(scope_dir, "parts", "alpha", "lib")
            parts_low = os.path.join(scope_dir, "parts", "alpha", "low")
            os.makedirs(parts_lib, exist_ok=True)
            os.makedirs(parts_low, exist_ok=True)

            writable_src = os.path.join(parts_lib, "alpha.py")
            with open(writable_src, "w", encoding="utf-8") as f:
                f.write(
                    "# --- CLEANROOM METADATA ---\n"
                    "# LAST_CLEANED: 2026-10-15T17:42:47Z\n"
                    "# LAST_CHANGED: 2026-10-14T17:45:00Z\n"
                    "# CHANGE: implement alpha\n"
                    "# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z\n"
                    "# DIRTY: some reason\n"
                    "# FEEDBACK:\n"
                    "# - please check type hints\n"
                    "# --- END CLEANROOM METADATA ---\n"
                    "def alpha(): pass\n"
                )

            readonly_src = os.path.join(parts_low, "alpha.pyi")
            with open(readonly_src, "w", encoding="utf-8") as f:
                f.write(
                    "# --- CLEANROOM METADATA ---\n"
                    "# LAST_CLEANED: 2026-10-15T17:42:47Z\n"
                    "# LAST_CHANGED: 2026-10-14T17:45:00Z\n"
                    "# CHANGE: define contract\n"
                    "# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z\n"
                    "# --- END CLEANROOM METADATA ---\n"
                    "def alpha() -> None: ...\n"
                )

            desc = self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir
            ws_writable = os.path.join(
                ws_dir, "test_scope", "parts", "alpha", "lib", "alpha.py"
            )
            ws_readonly = os.path.join(
                ws_dir, "test_scope", "parts", "alpha", "low", "alpha.pyi"
            )

            self.assertTrue(os.path.isfile(ws_writable))
            self.assertTrue(os.path.isfile(ws_readonly))

            with open(ws_writable, "r", encoding="utf-8") as f:
                writable_content = f.read()
            self.assertNotIn("CHANGE:", writable_content)
            self.assertNotIn("CHANGES:", writable_content)
            self.assertNotIn("CODE_HASH:", writable_content)
            self.assertIn("- please check type hints", writable_content)
            self.assertNotIn("LAST_CLEANED:", writable_content)
            self.assertNotIn("LAST_CHANGED:", writable_content)
            self.assertNotIn("SPEC_QA_AUDIT:", writable_content)
            self.assertNotIn("DIRTY:", writable_content)

            with open(ws_readonly, "r", encoding="utf-8") as f:
                readonly_content = f.read()
            self.assertIn("CHANGE: define contract", readonly_content)
            self.assertNotIn("CODE_HASH:", readonly_content)
            self.assertNotIn("LAST_CLEANED:", readonly_content)
            self.assertNotIn("LAST_CHANGED:", readonly_content)
            self.assertNotIn("SPEC_QA_AUDIT:", readonly_content)

            manifest_path = os.path.join(ws_dir, ".autofab", "pull_manifest.json")
            self.assertTrue(os.path.isfile(manifest_path))
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
            self.assertIn("code_hash", manifest_data.get("parts/alpha/lib/alpha.py", {}))

    def test_minimal_hermetic_workspace_provisioning_and_clutter_eradication(
        self,
    ) -> None:
        """Verifies Task 2: minimal hermetic workspace contains strictly required files without clutter."""
        with tempfile.TemporaryDirectory() as repo_root:
            parts_d = os.path.join(repo_root, "test_scope", "parts")
            os.makedirs(parts_d, exist_ok=True)
            with open(
                os.path.join(parts_d, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write('methodology = "autofab_py"\n')

            meth_d = os.path.join(repo_root, "autofab_py")
            os.makedirs(os.path.join(meth_d, "guides"), exist_ok=True)
            os.makedirs(os.path.join(meth_d, "templates"), exist_ok=True)
            os.makedirs(os.path.join(meth_d, "support", "lib"), exist_ok=True)

            with open(
                os.path.join(meth_d, app_info.DEFAULT_ROLES_FILE), "w", encoding="utf-8"
            ) as f:
                f.write(
                    "[methodology]\nname = 'autofab_py'\n\n"
                    "[roles.lib]\nname = 'lib'\nsrc_pattern = '{unit_dir}/lib/{unit_name}.py'\n"
                    "guide = 'guides/low_to_lib.md'\n\n"
                    "[roles.qa]\nname = 'qa'\naudit_tag = 'QA_AUDIT'\nguide = 'guides/qa.md'\n"
                )
            with open(
                os.path.join(meth_d, "pyright_spec.json"), "w", encoding="utf-8"
            ) as f:
                f.write("{}\n")
            with open(
                os.path.join(meth_d, "guides", "low_to_lib.md"), "w", encoding="utf-8"
            ) as f:
                f.write("# low to lib guide\n")
            with open(
                os.path.join(meth_d, "guides", "qa.md"), "w", encoding="utf-8"
            ) as f:
                f.write("# qa guide\n")
            with open(
                os.path.join(meth_d, "templates", "lib.template.py"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("# lib template\n")
            with open(
                os.path.join(meth_d, "support", "lib", "lifecycle.py"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("class LifecycleRegistry:\n    pass\n")
            with open(
                os.path.join(meth_d, "support", "lib", "build_lint_common.py"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("# internal oracle\n")

            with open(
                os.path.join(repo_root, ".python-version"), "w", encoding="utf-8"
            ) as f:
                f.write("3.12.0\n")
            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\nreadme = 'README.md'\n")

            desc = self.provisioner.commission(
                role_name="qa",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir

            # 1. No manifest dumps or pyright_spec.json in workspace root
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, app_info.DEFAULT_ROLES_FILE))
            )
            self.assertFalse(
                os.path.exists(
                    os.path.join(ws_dir, f"{app_info.APP_NAME}_python_roles.toml")
                )
            )
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "pyright_spec.json")))

            # 2. No templates/ directory in workspace root
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "templates")))

            # 3. No redundant methodology directory in workspace root
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "autofab_py")))

            # 4. Selective single-guide provisioning: only qa.md, not low_to_lib.md
            self.assertTrue(os.path.isfile(os.path.join(ws_dir, "guides", "qa.md")))
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, "guides", "low_to_lib.md"))
            )

            # 5. Minimal runtime support: lifecycle.pyc present, raw .py and internal oracles excluded
            self.assertTrue(
                os.path.isfile(os.path.join(ws_dir, "support", "lib", "lifecycle.pyc"))
            )
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, "support", "lib", "lifecycle.py"))
            )
            self.assertFalse(
                os.path.exists(
                    os.path.join(ws_dir, "support", "lib", "build_lint_common.py")
                )
            )

            # 6. Runner tools in bin/ are valid zipapps with roles.toml bundled
            import zipfile

            check_tool = os.path.join(ws_dir, "bin", "check_files")
            self.assertTrue(os.path.isfile(check_tool))
            with zipfile.ZipFile(check_tool, "r") as zf:
                self.assertIn(app_info.DEFAULT_ROLES_FILE, zf.namelist())
                roles_content = zf.read(app_info.DEFAULT_ROLES_FILE).decode("utf-8")
                self.assertIn("[roles.qa]", roles_content)
                self.assertIn("audit_tag = 'QA_AUDIT'", roles_content)

    def test_auditor_workspace_omits_git_and_revert(self) -> None:
        """Auditor role workspace omits .git, bin/revert, and bin/checkpoint."""
        with tempfile.TemporaryDirectory() as td:
            repo_root = os.path.join(td, "repo")
            os.makedirs(repo_root, exist_ok=True)
            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\n")
            desc = self.provisioner.commission(
                role_name="qa",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir
            self.assertFalse(os.path.exists(os.path.join(ws_dir, ".git")))
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "bin", "revert")))
            self.assertFalse(os.path.exists(os.path.join(ws_dir, "bin", "checkpoint")))

            # Author role has .git and revert/checkpoint
            desc_author = self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_author = desc_author.workspace_dir
            self.assertTrue(os.path.isdir(os.path.join(ws_author, ".git")))
            self.assertTrue(os.path.isfile(os.path.join(ws_author, "bin", "revert")))
            self.assertTrue(
                os.path.isfile(os.path.join(ws_author, "bin", "checkpoint"))
            )

    def test_commission_multi_segment_dir_scope_ancestor_inits_and_pythonpath(
        self,
    ) -> None:
        """Requirement: Multi-segment dir_scope projects leaf scope into workspace and configures pythonpath."""
        with tempfile.TemporaryDirectory() as td:
            repo_root = os.path.join(td, "repo")
            scope_dir = os.path.join(repo_root, "benchmarks", "runs", "flight_1")
            os.makedirs(scope_dir, exist_ok=True)
            with open(
                os.path.join(repo_root, "benchmarks", "__init__.py"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write('"""Benchmarks container."""\n')
            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write(
                    "[project]\nname = 'test'\n[tool.pytest.ini_options]\npythonpath = ['.']\n"
                )

            desc = self.provisioner.commission(
                role_name="lib",
                dir_scope="benchmarks/runs/flight_1",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir
            # Verify leaf scope is projected and ancestor container dirs are NOT created
            self.assertFalse(
                os.path.exists(os.path.join(ws_dir, "benchmarks"))
            )
            self.assertTrue(
                os.path.isdir(os.path.join(ws_dir, "flight_1"))
            )

            # Verify pyproject.toml pythonpath contains flight_1 and flight_1/parts
            ws_pyproj = os.path.join(ws_dir, "pyproject.toml")
            self.assertTrue(os.path.isfile(ws_pyproj))
            with open(ws_pyproj, "r", encoding="utf-8") as f:
                pyproj_content = f.read()
            self.assertIn('"flight_1"', pyproj_content)
            self.assertIn('"flight_1/parts"', pyproj_content)
            self.assertNotIn('"benchmarks"', pyproj_content)

    def test_lock_and_unlock_workspace_directories(self) -> None:
        """Tests that lock_workspace_directories locks read-only directories to 0o555 and unlock restores to 0o755."""
        with tempfile.TemporaryDirectory() as td:
            repo_root = os.path.join(td, "repo")
            os.makedirs(repo_root, exist_ok=True)
            with open(
                os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8"
            ) as f:
                f.write("[project]\nname = 'test'\n")
            desc = self.provisioner.commission(
                role_name="lib",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir
            guides_dir = os.path.join(ws_dir, "guides")
            os.makedirs(guides_dir, exist_ok=True)
            support_dir = os.path.join(ws_dir, "support", "lib")
            os.makedirs(support_dir, exist_ok=True)
            lib_dir = os.path.join(ws_dir, "test_scope", "parts", "part_a", "lib")
            os.makedirs(lib_dir, exist_ok=True)
            with open(os.path.join(lib_dir, "part_a_impl.py"), "w") as f:
                f.write("# lib target\n")
            low_dir = os.path.join(ws_dir, "test_scope", "parts", "part_a", "low")
            os.makedirs(low_dir, exist_ok=True)
            with open(os.path.join(low_dir, "part_a.pyi"), "w") as f:
                f.write("# contract\n")

            # Lock workspace
            self.provisioner.lock_workspace_directories(
                ws_dir, role_name="lib", dir_scope="test_scope", repo_root=repo_root
            )

            # lib_dir and bin and root must be 0o755
            self.assertEqual(os.stat(ws_dir).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(os.path.join(ws_dir, "bin")).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(lib_dir).st_mode & 0o777, 0o755)

            # guides, support, and low must be 0o555
            self.assertEqual(os.stat(guides_dir).st_mode & 0o777, 0o555)
            self.assertEqual(os.stat(support_dir).st_mode & 0o777, 0o555)
            self.assertEqual(os.stat(low_dir).st_mode & 0o777, 0o555)

            # Unlock workspace
            self.provisioner.unlock_workspace_directories(ws_dir)

            # All directories must now be 0o755
            self.assertEqual(os.stat(guides_dir).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(support_dir).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(low_dir).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(lib_dir).st_mode & 0o777, 0o755)

    def test_commission_copies_component_override_guides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = os.path.join(tmp_dir, "repo")
            scope_parts = os.path.join(repo_root, "test_scope", "parts", "alpha")
            os.makedirs(os.path.join(scope_parts, "high"), exist_ok=True)
            os.makedirs(os.path.join(repo_root, "guides"), exist_ok=True)
            with open(os.path.join(repo_root, "pyproject.toml"), "w", encoding="utf-8") as f:
                f.write("[project]\nname = 'test'\n")
            with open(os.path.join(repo_root, "guides", "intf.md"), "w", encoding="utf-8") as f:
                f.write("# intf guide\n")
            with open(os.path.join(repo_root, "guides", "impl.md"), "w", encoding="utf-8") as f:
                f.write("# impl guide\n")
            with open(os.path.join(scope_parts, "high", "alpha.md"), "w", encoding="utf-8") as f:
                f.write("# alpha interface component\n")
            with open(os.path.join(repo_root, "test_scope", app_info.DEFAULT_CONFIG_FILE), "w", encoding="utf-8") as f:
                f.write(f'methodology = "{app_info.DEFAULT_ROLES_FILE}"\n')
            with open(os.path.join(repo_root, app_info.DEFAULT_ROLES_FILE), "w", encoding="utf-8") as f:
                f.write(
                    "[methodology]\nname = 'python'\n\n"
                    "[roles.low]\nname = 'low'\nsrc_pattern = '{unit_dir}/low/{unit_name}.pyi'\n\n"
                    "[roles.pretense]\nname = 'pretense'\n"
                    "src_pattern = '{unit_dir}/pretense/{unit_name}_pretense.py'\n"
                    "active_component_types = ['interface', 'implementation']\n\n"
                    "[roles.pretense.interface]\nguide = 'guides/intf.md'\n\n"
                    "[roles.pretense.implementation]\nguide = 'guides/impl.md'\n"
                )
            self.ws_registry.roles.append(
                roles.RoleDefinition(
                    role_name="pretense",
                    guide_path="",
                    writable_file_patterns=["pretense/*_pretense.py"],
                    readonly_file_patterns=["guides/*.md", "low/*.pyi"],
                    feedback_role_deps=[],
                    src_pattern="{unit_dir}/pretense/{unit_name}_pretense.py",
                    active_component_types=["interface", "implementation"],
                    component_overrides={
                        "interface": roles.ComponentRoleOverrides(
                            guide_path="guides/intf.md"
                        ),
                        "implementation": roles.ComponentRoleOverrides(
                            guide_path="guides/impl.md"
                        ),
                    },
                )
            )
            desc = self.provisioner.commission(
                role_name="pretense",
                dir_scope="test_scope",
                repo_root=repo_root,
            )
            ws_dir = desc.workspace_dir
            self.assertTrue(os.path.isfile(os.path.join(ws_dir, "guides", "intf.md")))
            self.assertTrue(os.path.isfile(os.path.join(ws_dir, "guides", "impl.md")))

    def test_commission_split_component_workspaces(self) -> None:
        with tempfile.TemporaryDirectory() as repo_root:
            scope = os.path.join(repo_root, "test_scope", "parts", "mod")
            for sub in ("low", "pretense"):
                os.makedirs(os.path.join(scope, sub), exist_ok=True)
            with open(os.path.join(scope, "low", "foo.pyi"), "w", encoding="utf-8") as f:
                f.write("# interface spec\n")
            with open(os.path.join(scope, "low", "foo_impl.pyi"), "w", encoding="utf-8") as f:
                f.write("# impl spec\n")
            with open(os.path.join(scope, "low", "foo_ext.pyi"), "w", encoding="utf-8") as f:
                f.write("# ext spec\n")
            with open(os.path.join(scope, "pretense", "foo_pretense.py"), "w", encoding="utf-8") as f:
                f.write("# interface pretense\n")
            with open(os.path.join(scope, "pretense", "foo_impl_pretense.py"), "w", encoding="utf-8") as f:
                f.write("# impl pretense\n")

            self.ws_registry.roles.append(
                roles.RoleDefinition(
                    role_name="pretense",
                    guide_path="",
                    writable_file_patterns=["pretense/*_pretense.py"],
                    readonly_file_patterns=["low/*.pyi"],
                    feedback_role_deps=[],
                    src_pattern="{unit_dir}/pretense/{unit_name}_pretense.py",
                    active_component_types=["interface", "implementation"],
                    split_component_workspaces=True,
                )
            )

            intf_desc = self.provisioner.commission(
                role_name="pretense",
                dir_scope="test_scope",
                repo_root=repo_root,
                component_type="interface",
            )
            intf_ws = os.path.join(intf_desc.workspace_dir, "test_scope", "parts", "mod")
            self.assertTrue(os.path.isfile(os.path.join(intf_ws, "low", "foo.pyi")))
            self.assertTrue(os.path.isfile(os.path.join(intf_ws, "pretense", "foo_pretense.py")))
            self.assertFalse(os.path.exists(os.path.join(intf_ws, "low", "foo_impl.pyi")))
            self.assertFalse(os.path.exists(os.path.join(intf_ws, "low", "foo_ext.pyi")))
            self.assertFalse(os.path.exists(os.path.join(intf_ws, "pretense", "foo_impl_pretense.py")))

            impl_desc = self.provisioner.commission(
                role_name="pretense",
                dir_scope="test_scope",
                repo_root=repo_root,
                component_type="implementation",
            )
            impl_ws = os.path.join(impl_desc.workspace_dir, "test_scope", "parts", "mod")
            self.assertTrue(os.path.isfile(os.path.join(impl_ws, "low", "foo.pyi")))
            self.assertTrue(os.path.isfile(os.path.join(impl_ws, "low", "foo_impl.pyi")))
            self.assertTrue(os.path.isfile(os.path.join(impl_ws, "pretense", "foo_impl_pretense.py")))
            intf_in_impl = os.path.join(impl_ws, "pretense", "foo_pretense.py")
            self.assertTrue(os.path.isfile(intf_in_impl))
            self.assertEqual(os.stat(intf_in_impl).st_mode & 0o777, 0o444)
            impl_writable = os.path.join(impl_ws, "pretense", "foo_impl_pretense.py")
            self.assertEqual(os.stat(impl_writable).st_mode & 0o777, 0o644)


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-20T23:45:00Z
# LAST_CHANGED: 2026-11-11T14:00:00Z
# CHANGE: Add test_lock_and_unlock_workspace_directories
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

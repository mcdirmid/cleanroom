"""Unit tests for roles_impl."""

from __future__ import annotations
import os
import tempfile
import unittest
from support.lib.lifecycle import LifecycleTestCase, enter_phase
from autofab.parts.agent.lib import session as agent_session
from autofab.parts.workspace.lib import roles, roles_impl
from autofab.parts.workspace.lib.roles_impl import RoleResolver
from support.lib import app_info


class WorkspaceRolesImplTest(LifecycleTestCase):
    def setUp(self) -> None:
        super().setUp()
        roles_impl.__initialize__(self.registry)
        self.phase_cm = enter_phase(agent_session.agent_session, registry=self.registry)
        self.scope = self.phase_cm.__enter__()
        self.resolver = self.scope.get_singleton(RoleResolver)

    def tearDown(self) -> None:
        self.phase_cm.__exit__(None, None, None)

    def test_resolve_standard_role_definition(self) -> None:
        role_def = self.resolver.resolve_role_definition("lib")
        self.assertEqual(role_def.role_name, "lib")
        self.assertIn("lib/*.py", role_def.writable_file_patterns)
        self.assertIn("low/*.pyi", role_def.readonly_file_patterns)
        self.assertEqual(list(role_def.silent_cross_role_deps), ["lib"])
        self.assertEqual(list(role_def.star_role_deps), ["low"])

    def test_resolve_auditor_role_definition(self) -> None:
        qa_def = self.resolver.resolve_role_definition(":qa")
        self.assertEqual(qa_def.role_name, "qa")
        self.assertEqual(qa_def.writable_file_patterns, [])
        self.assertEqual(qa_def.audit_tag, "QA_AUDIT")

    def test_unknown_role_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            self.resolver.resolve_role_definition("nonexistent_role_xyz")

    def test_list_roles(self) -> None:
        roles = self.resolver.list_roles()
        role_names = [r.role_name for r in roles]
        for expected in (
            "high",
            "scenario",
            "planning",
            "low",
            "spec_qa",
            "lib",
            "test",
            "qa",
            "coverage",
        ):
            self.assertIn(expected, role_names)

    def test_reject_redundant_feedback_in_role_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    "[roles.bad]\n"
                    'role_deps = ["other"]\n'
                    'feedback_role_deps = ["other"]\n'
                )
            with self.assertRaises(ValueError) as ctx:
                self.resolver.list_roles(repo_root=tmp_dir)
            self.assertIn("redundantly declares feedback_role_deps", str(ctx.exception))

    def test_reject_redundant_star_in_role_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.bad]\nrole_deps = ["other"]\nstar_role_deps = ["other"]\n'
                )
            with self.assertRaises(ValueError) as ctx:
                self.resolver.list_roles(repo_root=tmp_dir)
            self.assertIn("redundantly declares star_role_deps", str(ctx.exception))

    def test_reject_conflicting_silent_role_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.bad]\nrole_deps = ["other"]\nsilent_role_deps = ["other"]\n'
                )
            with self.assertRaises(ValueError) as ctx:
                self.resolver.list_roles(repo_root=tmp_dir)
            self.assertIn(
                "both a role dependency and a silent role dependency",
                str(ctx.exception),
            )

    def test_reject_auditor_in_role_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    "[roles.auditor]\n"
                    'audit_tag = "AUDITOR_AUDIT"\n\n'
                    "[roles.dev]\n"
                    'role_deps = ["auditor"]\n'
                )
            with self.assertRaises(ValueError) as ctx:
                self.resolver.list_roles(repo_root=tmp_dir)
            self.assertIn(
                "Auditor roles can only be silent_role_deps", str(ctx.exception)
            )

    def test_list_roles_pipeline_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.lib]\nsrc_pattern = "lib/{unit}.py"\n\n'
                    '[roles.test]\nsrc_pattern = "tests/{unit}_test.py"\npipeline = "standard"\n\n'
                    '[roles.pretense]\nsrc_pattern = "pretense/{unit}_pretense.py"\npipeline = "pretense"\n'
                )
            # Create a dir_scope with config setting pipeline = "pretense"
            scope_dir = os.path.join(tmp_dir, "my_scope")
            os.makedirs(scope_dir)
            with open(
                os.path.join(scope_dir, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write('pipeline = "pretense"\n')

            roles = self.resolver.list_roles(repo_root=tmp_dir, dir_scope="my_scope")
            role_names = [r.role_name for r in roles]
            self.assertIn("lib", role_names)
            self.assertIn("pretense", role_names)
            self.assertNotIn("test", role_names)

            # Create standard scope
            std_dir = os.path.join(tmp_dir, "std_scope")
            os.makedirs(std_dir)
            with open(
                os.path.join(std_dir, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write('pipeline = "standard"\n')

            std_roles = self.resolver.list_roles(
                repo_root=tmp_dir, dir_scope="std_scope"
            )
            std_names = [r.role_name for r in std_roles]
            self.assertIn("lib", std_names)
            self.assertIn("test", std_names)
            self.assertNotIn("pretense", std_names)

            # Unconfigured scope defaults to standard pipeline
            unconf_dir = os.path.join(tmp_dir, "unconf_scope")
            os.makedirs(unconf_dir)
            unconf_roles = self.resolver.list_roles(
                repo_root=tmp_dir, dir_scope="unconf_scope"
            )
            unconf_names = [r.role_name for r in unconf_roles]
            self.assertIn("lib", unconf_names)
            self.assertIn("test", unconf_names)
            self.assertNotIn("pretense", unconf_names)

            # Combined pipeline
            comb_dir = os.path.join(tmp_dir, "comb_scope")
            os.makedirs(comb_dir)
            with open(
                os.path.join(comb_dir, app_info.DEFAULT_CONFIG_FILE),
                "w",
                encoding="utf-8",
            ) as f:
                f.write('pipeline = "combined"\n')
            comb_roles = self.resolver.list_roles(
                repo_root=tmp_dir, dir_scope="comb_scope"
            )
            comb_names = [r.role_name for r in comb_roles]
            self.assertIn("lib", comb_names)
            self.assertIn("test", comb_names)
            self.assertIn("pretense", comb_names)

    def test_src_patterns_parsing_and_dependency_propagation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    "[roles.baseline_a]\n"
                    "name = 'baseline_a'\n"
                    'src_patterns = ["{unit_dir}/lib_a/{unit_name}.py", "{unit_dir}/tests_a/{unit_name}_fixed_test.py"]\n\n'
                    "[roles.auditor]\n"
                    "name = 'auditor'\n"
                    "role_deps = []\n"
                    'feedback_role_deps = ["baseline_a"]\n'
                )
            r_base = self.resolver.resolve_role_definition(
                "baseline_a", repo_root=tmp_dir
            )
            self.assertEqual(
                r_base.src_patterns,
                (
                    "{unit_dir}/lib_a/{unit_name}.py",
                    "{unit_dir}/tests_a/{unit_name}_fixed_test.py",
                ),
            )
            self.assertEqual(r_base.src_pattern, "{unit_dir}/lib_a/{unit_name}.py")
            self.assertIn("lib_a/*.py", r_base.writable_file_patterns)
            self.assertIn("tests_a/*.py", r_base.writable_file_patterns)

            r_audit = self.resolver.resolve_role_definition(
                "auditor", repo_root=tmp_dir
            )
            self.assertIn("lib_a/*.py", r_audit.readonly_file_patterns)
            self.assertIn("tests_a/*.py", r_audit.readonly_file_patterns)

    def test_component_overrides_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.pretense]\n'
                    'src_pattern = "{unit_dir}/pretense/{unit_name}_pretense.py"\n'
                    'active_component_types = ["interface", "implementation"]\n\n'
                    '[roles.pretense.interface]\n'
                    'guide = "guides/pretense_intf.md"\n'
                    'verify_template = "lint --interface"\n\n'
                    '[roles.pretense.implementation]\n'
                    'guide = "guides/pretense_impl.md"\n'
                    'verify_template = "lint --implementation"\n'
                    'silent_cross_role_deps = ["lib"]\n'
                )
            r_pretense = self.resolver.resolve_role_definition(
                "pretense", repo_root=tmp_dir
            )
            self.assertIn("guides/*.md", r_pretense.readonly_file_patterns)
            self.assertEqual(
                r_pretense.component_overrides["interface"].guide_path,
                "guides/pretense_intf.md",
            )
            self.assertEqual(
                r_pretense.component_overrides["interface"].verify_template,
                "lint --interface",
            )
            self.assertEqual(
                r_pretense.component_overrides["implementation"].guide_path,
                "guides/pretense_impl.md",
            )
            self.assertEqual(
                r_pretense.component_overrides["implementation"].silent_cross_role_deps,
                ("lib",),
            )

    def test_auto_submit_and_explicit_audit_tag_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.pretense_spec_qa]\n'
                    'src_pattern = ""\n'
                    'audit_tag = "PRE_REQ_AUDIT"\n'
                    'auto_submit = false\n'
                )
            r_req = self.resolver.resolve_role_definition(
                "pretense_spec_qa", repo_root=tmp_dir
            )
            self.assertEqual(r_req.audit_tag, "PRE_REQ_AUDIT")
            self.assertFalse(r_req.auto_submit)

    def test_split_component_workspaces_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.pretense]\n'
                    'src_pattern = "{unit_dir}/pretense/{unit_name}_pretense.py"\n'
                    'split_component_workspaces = true\n'
                    '[roles.other]\n'
                    'src_pattern = "{unit_dir}/other/{unit_name}.py"\n'
                )
            r_pretense = self.resolver.resolve_role_definition("pretense", repo_root=tmp_dir)
            r_other = self.resolver.resolve_role_definition("other", repo_root=tmp_dir)
            self.assertTrue(r_pretense.split_component_workspaces)
            self.assertFalse(r_other.split_component_workspaces)

    def test_experiment_conditional_roles_and_dependencies(self) -> None:
        from support.lib import experiments

        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, app_info.DEFAULT_ROLES_FILE)
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.lib]\nsrc_pattern = "lib/{unit}.py"\n\n'
                    '[roles.test]\nsrc_pattern = "tests/{unit}_test.py"\n\n'
                    '[roles.test_spec_qa]\n'
                    'enabled_if = "not skip_spec_qa"\n'
                    'src_pattern = ""\n'
                    'audit_tag = "TEST_REQ_AUDIT"\n'
                    'feedback_role_deps = ["test"]\n\n'
                    '[roles.qa]\n'
                    'src_pattern = ""\n'
                    'silent_role_deps = ["test_spec_qa"]\n'
                    'feedback_role_deps = ["lib", "test"]\n\n'
                    '[[roles.qa.when]]\n'
                    'condition = "skip_spec_qa"\n'
                    'silent_role_deps = []\n\n'
                    '[fused_roles.baseline]\n'
                    'roles = ["lib", "test", "test_spec_qa", "qa"]\n'
                )
            try:
                experiments.set_active_experiments(set())
                roles_default = {r.role_name for r in self.resolver.list_roles(repo_root=tmp_dir)}
                self.assertIn("test_spec_qa", roles_default)
                qa_default = self.resolver.resolve_role_definition("qa", repo_root=tmp_dir)
                self.assertEqual(list(qa_default.silent_role_deps), ["test_spec_qa"])
                base_default = self.resolver.resolve_role_definition("baseline", repo_root=tmp_dir)
                self.assertIn("test_spec_qa", base_default.fused_roles)

                experiments.set_active_experiments({"skip_spec_qa"})
                roles_skipped = {r.role_name for r in self.resolver.list_roles(repo_root=tmp_dir)}
                self.assertNotIn("test_spec_qa", roles_skipped)
                with self.assertRaises(KeyError):
                    self.resolver.resolve_role_definition("test_spec_qa", repo_root=tmp_dir)
                qa_skipped = self.resolver.resolve_role_definition("qa", repo_root=tmp_dir)
                self.assertEqual(list(qa_skipped.silent_role_deps), [])
                base_skipped = self.resolver.resolve_role_definition("baseline", repo_root=tmp_dir)
                self.assertNotIn("test_spec_qa", base_skipped.fused_roles)
            finally:
                experiments.set_active_experiments(None)

    def test_parameterized_roles_and_fused_dag_nodes(self) -> None:
        """Verifies role parameterization, fused-role plumbing, and dag_node listing."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = os.path.join(tmp_dir, "autofab_roles.toml")
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(
                    '[roles.low]\n'
                    'src_pattern = "{unit_dir}/low/{unit_name}.pyi"\n'
                    'guide = "guides/low.md"\n\n'
                    '[roles.lib]\n'
                    'abstract = true\n'
                    'params = { slot_dir = "lib" }\n'
                    'src_pattern = "{unit_dir}/{slot_dir}/{unit_name}.py"\n'
                    'star_role_deps = ["low"]\n'
                    'guide = "guides/lib.md"\n\n'
                    '[roles.test]\n'
                    'abstract = true\n'
                    'params = { slot_dir = "tests" }\n'
                    'src_pattern = "{unit_dir}/{slot_dir}/{unit_name}_test.py"\n'
                    'star_role_deps = ["low"]\n'
                    'guide = "guides/test.md"\n\n'
                    '[roles.slot_spec_qa]\n'
                    'abstract = true\n'
                    'params = { slot = "a", test_dir = "tests_a" }\n'
                    'feedback_role_deps = ["dual_base_{slot}"]\n'
                    'pipeline = "dual_baseline"\n'
                    'guide = "guides/spec_qa.md"\n'
                    '[roles.slot_spec_qa.instances.a]\n'
                    'params = { slot = "a", test_dir = "tests_a" }\n'
                    '[roles.slot_spec_qa.instances.b]\n'
                    'params = { slot = "b", test_dir = "tests_b" }\n\n'
                    '[fused_roles.dual_base]\n'
                    'abstract = true\n'
                    'pipeline = "dual_baseline"\n'
                    'roles = ["lib", "test"]\n'
                    'guide = "guides/lib.md"\n'
                    '[fused_roles.dual_base.instances.a]\n'
                    'params = { slot_dir = "slots/a" }\n'
                    '[fused_roles.dual_base.instances.b]\n'
                    'params = { slot_dir = "slots/b" }\n'
                )
            cfg_path = os.path.join(tmp_dir, "autofab.toml")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write('pipeline = "dual_baseline"\n')
            os.makedirs(os.path.join(tmp_dir, "pkg"), exist_ok=True)
            with open(os.path.join(tmp_dir, "pkg", "autofab.toml"), "w", encoding="utf-8") as f:
                f.write('pipeline = "dual_baseline"\n')

            listed = {r.role_name for r in self.resolver.list_roles(repo_root=tmp_dir, dir_scope="pkg")}
            self.assertIn("dual_base_a", listed)
            self.assertIn("dual_base_b", listed)
            self.assertIn("slot_spec_qa_a", listed)
            self.assertIn("slot_spec_qa_b", listed)
            self.assertNotIn("dual_base_a__lib", listed)

            base_a = self.resolver.resolve_role_definition("dual_base_a", repo_root=tmp_dir)
            self.assertTrue(base_a.dag_node)
            self.assertEqual(list(base_a.fused_roles), ["dual_base_a__lib", "dual_base_a__test"])
            lib_a = self.resolver.resolve_role_definition("dual_base_a__lib", repo_root=tmp_dir)
            self.assertEqual(lib_a.src_pattern, "{unit_dir}/slots/a/{unit_name}.py")
            qa_b = self.resolver.resolve_role_definition("slot_spec_qa_b", repo_root=tmp_dir)
            self.assertEqual(list(qa_b.feedback_role_deps), ["dual_base_b"])

    def test_explicit_readonly_file_patterns_suppresses_fused_lib_propagation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            with open(os.path.join(tmp_dir, "autofab_roles.toml"), "w", encoding="utf-8") as f:
                f.write(
                    """
[roles.low]
name = "low"
src_pattern = "{unit_dir}/low/{unit_name}.pyi"

[roles.dual_lib]
abstract = true
src_pattern = "{unit_dir}/{lib_dir}/{unit_name}.py"
star_role_deps = ["low"]

[roles.dual_test]
abstract = true
src_pattern = "{unit_dir}/{test_dir}/{unit_name}_test.py"
star_role_deps = ["low"]

[fused_roles.dual_base]
abstract = true
roles = ["dual_lib", "dual_test"]
star_role_deps = ["low"]

[fused_roles.dual_base.instances.a]
params = { slot = "a", lib_dir = "lib_a", test_dir = "tests_a" }
dag_node = true

[roles.slot_spec_qa]
abstract = true
params = { slot = "a", test_dir = "tests_a" }
readonly_file_patterns = ["{test_dir}/*_test.py"]
common_spec_roles = ["low"]
feedback_role_deps = ["dual_base_{slot}"]

[roles.slot_spec_qa.instances.a]
params = { slot = "a", test_dir = "tests_a" }

[roles.cross_qa]
common_spec_roles = ["low"]
feedback_role_deps = ["dual_base_a"]
"""
                )
            qa_a = self.resolver.resolve_role_definition("slot_spec_qa_a", repo_root=tmp_dir)
            self.assertIn("tests_a/*_test.py", qa_a.readonly_file_patterns)
            self.assertNotIn("lib_a/*.py", qa_a.readonly_file_patterns)

            cqa = self.resolver.resolve_role_definition("cross_qa", repo_root=tmp_dir)
            self.assertIn("lib_a/*.py", cqa.readonly_file_patterns)
            self.assertIn("tests_a/*.py", cqa.readonly_file_patterns)


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-10-31T20:47:00Z
# CHANGE: Add test for src_patterns parsing and dependency propagation in roles_impl_test
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

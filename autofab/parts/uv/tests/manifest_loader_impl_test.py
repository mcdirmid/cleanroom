"""Unit tests for manifest_loader_impl aligned with low-level specifications."""

import os
import shutil
import tempfile
import unittest
from typing import Dict, Optional, Sequence, Set

from autofab.parts.agent.lib.node_storage import (
    AgentStorage,
    NodeDefinition,
    TaskPrompt,
)
from autofab.parts.uv.lib.manifest_loader import (
    UvManifestLoader,
    TargetManifest,
)
from autofab.parts.uv.lib.manifest_loader_impl import (
    UvManifestLoader as UvManifestLoaderImpl,
    __initialize__,
)
from autofab.parts.core.lib import file_paths
from autofab.parts.uv.lib.target import UvTarget, NodeDirectory, TargetIdentifier
from autofab.parts.dag.lib.dag_storage import (
    DagDependency,
    DagMessage,
    DagNode,
    RoleAddress,
    UnitAddress,
)
from support.lib.lifecycle import LifecycleTestCase, enter_phase
from support.lib import app_info


def _make_dag_node(unit_address: str, role_address: str = "") -> DagNode:
    return DagNode(
        unit_address=UnitAddress(unit_address), role_address=RoleAddress(role_address)
    )


class FakeUvTarget:
    tier = "system"

    def normalize_target(self, target_identifier: TargetIdentifier) -> DagNode:
        ident_str = str(target_identifier).strip()
        role_part = ""
        if "#" in ident_str:
            ident_str, role_part = ident_str.split("#", 1)
        if ":" not in ident_str:
            pkg = ident_str
            target_name = pkg.split("/")[-1] if "/" in pkg else pkg
            ident_str = f"{pkg}:{target_name}"
        return DagNode(
            unit_address=UnitAddress(ident_str), role_address=RoleAddress(role_part)
        )

    def extract_node_dir(self, node: DagNode) -> NodeDirectory:
        raw_pkg = node.unit_address.split(":", 1)[0].lstrip("/")
        return NodeDirectory(file_paths.PathString(raw_pkg))


class FakeAgentStorage:
    tier = "system"

    def __init__(self) -> None:
        self._definitions: Dict[DagNode, NodeDefinition] = {}
        self._dependencies: Dict[DagNode, Set[DagDependency]] = {}
        self._feedback_dependencies: Dict[DagNode, Set[DagNode]] = {}
        self._source_files: Dict[DagNode, str] = {}
        self._silent_source_files: Dict[DagNode, Sequence[str]] = {}
        self._messages: Dict[DagNode, Set[DagMessage]] = {}

    def store_feedback_dependencies(
        self, node: DagNode, feedback_dependencies: Set[DagNode]
    ) -> None:
        self._feedback_dependencies[node] = set(feedback_dependencies)

    def get_feedback_dependencies(self, node: DagNode) -> Set[DagNode]:
        return set(self._feedback_dependencies.get(node, set()))

    def get_node_definition(self, node: DagNode) -> Optional[NodeDefinition]:
        return self._definitions.get(node)

    def store_node_definition(self, node: DagNode, definition: NodeDefinition) -> None:
        self._definitions[node] = definition

    def get_dependencies(self, node: DagNode) -> Set[DagDependency]:
        return set(self._dependencies.get(node, set()))

    def store_dependencies(
        self, node: DagNode, dependencies: Set[DagDependency]
    ) -> None:
        self._dependencies[node] = set(dependencies)

    def record_source_file(self, node: DagNode, path: str) -> None:
        self._source_files[node] = path

    def get_source_file(self, node: DagNode) -> Optional[str]:
        return self._source_files.get(node)

    def store_silent_source_files(self, node: DagNode, paths: Sequence[str]) -> None:
        self._silent_source_files[node] = list(paths)

    def get_messages(self, node: DagNode) -> Set[DagMessage]:
        return set(self._messages.get(node, set()))

    def add_message(self, message: DagMessage, to: DagNode) -> None:
        self._messages.setdefault(to, set()).add(message)

    def clear_messages(self, node: DagNode) -> None:
        self._messages.pop(node, None)

    def is_dirty(self, node: DagNode) -> bool:
        return bool(self._messages.get(node))


class TestUvManifestLoaderImpl(LifecycleTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.test_dir = tempfile.mkdtemp()
        self.old_cwd = os.getcwd()
        os.chdir(self.test_dir)
        os.environ["BUILD_WORKSPACE_DIRECTORY"] = self.test_dir


        self.target_utils = FakeUvTarget()
        self.storage = FakeAgentStorage()

        self.registry.register_instance(
            self.target_utils, keys=[UvTarget], tier="system"
        )
        self.registry.register_instance(
            self.storage, keys=[AgentStorage], tier="system"
        )

        # Setup mock roles file
        toml_content = """
[roles.high]
src_pattern = "{unit_dir}/high/{unit_name}.md"
active_component_types = ["implementation", "assembly", "interface", "external"]

[roles.lib]
src_pattern = "{unit_dir}/lib/{unit_name}.py"
prompt_template = "Implement {unit_name} as {component_type} in {unit_dir}/lib/{unit_name}.py"
verify_template = "pytest {unit_dir}/tests/{unit_name}_test.py"
guide = "//guides:lib"
active_component_types = ["implementation"]
role_deps = ["low"]
star_role_deps = ["lib"]
feedback_role_deps = ["qa"]
silent_role_deps = ["low"]
allows_step_mode = true

[roles.spec_qa]
src_pattern = ""
prompt_template = "Audit spec for {unit_name}"
verify_template = ""
guide = "//guides:spec_qa"
active_component_types = ["implementation", "assembly"]
role_deps = ["high", "planning"]
star_role_deps = []
feedback_role_deps = ["planning"]
silent_role_deps = []
allows_step_mode = false
"""
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLES_FILE),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(toml_content)
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_CONFIG_FILE),
            "w",
            encoding="utf-8",
        ) as f:
            f.write('methodology = "//"\n')

    def tearDown(self) -> None:
        os.chdir(self.old_cwd)
        os.environ.pop("BUILD_WORKSPACE_DIRECTORY", None)
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_retrieve_manifest_happy_path(self) -> None:
        """CUJ: Retrieving and evaluating target manifest for active role."""
        node = _make_dag_node("//pkg/sub:my_unit", "lib")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "my_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write(
                "# implementation component\n\nimports: //other/pkg:other_unit\nimplements: iface_unit\n\n## Summary\n"
            )

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None

            self.assertEqual(manifest.label, "//pkg/sub:my_unit#lib")
            self.assertEqual(manifest.source_file, "pkg/sub/lib/my_unit.py")
            self.assertEqual(
                manifest.task_prompt,
                "Implement my_unit as implementation in pkg/sub/lib/my_unit.py",
            )
            self.assertEqual(
                manifest.verification_check, "pytest pkg/sub/tests/my_unit_test.py"
            )
            self.assertEqual(manifest.guide_target, "//guides:lib")
            self.assertTrue(manifest.allows_step_mode)

            # Dependencies: intra-unit role_dep (//pkg/sub:my_unit#low)
            # plus inter-unit star_role_deps from imports (//other/pkg:other_unit#lib)
            # and implements (//pkg/sub:iface_unit#lib)
            expected_deps = {
                "//pkg/sub:my_unit#low",
                "//other/pkg:other_unit#lib",
                "//pkg/sub:iface_unit#lib",
            }
            self.assertEqual(set(manifest.dependencies), expected_deps)
            self.assertEqual(
                set(manifest.silent_dependencies), {"//pkg/sub:my_unit#low"}
            )
            self.assertEqual(
                set(manifest.feedback_dependencies), {"//pkg/sub:my_unit#qa"}
            )

    def test_retrieve_manifest_inactive_component_type(self) -> None:
        """CUJ: Synthesizing promptless pass-through node when component type is not active."""
        node = _make_dag_node("//pkg/sub:asm_unit", "lib")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "asm_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write("# assembly component\n\nassembles: part1, part2\n")

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None

            self.assertEqual(manifest.label, "//pkg/sub:asm_unit#lib")
            self.assertIsNone(manifest.task_prompt)
            self.assertIsNone(manifest.source_file)
            self.assertFalse(manifest.allows_step_mode)
            expected = {
                "//pkg/sub:part1#lib",
                "//pkg/sub:part2#lib",
                "//pkg/sub:asm_unit#low",
            }
            self.assertEqual(set(manifest.dependencies), expected)

    def test_retrieve_manifest_cross_package_bare_unit(self) -> None:
        """CUJ: Resolving bare unit name across sibling packages in parts root."""
        os.makedirs(os.path.join(self.test_dir, "parts/pkg_a/high"), exist_ok=True)
        os.makedirs(os.path.join(self.test_dir, "parts/pkg_b/high"), exist_ok=True)
        with open(
            os.path.join(self.test_dir, "parts/pkg_a/high/unit_a.md"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write("# implementation component\n\n## Summary\n")
        with open(
            os.path.join(self.test_dir, "parts/pkg_b/high/unit_b.md"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write("# implementation component\n\nimports: unit_a\n\n## Summary\n")

        node = _make_dag_node("//parts/pkg_b:unit_b", "lib")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None
            # Must resolve bare unit_a to //parts/pkg_a:unit_a#lib, not //parts/pkg_b:unit_a#lib
            self.assertIn("//parts/pkg_a:unit_a#lib", manifest.dependencies)

    def test_load_manifest_populates_storage(self) -> None:
        """CUJ: Loading manifest populates agent and dag storage."""
        node = _make_dag_node("//pkg/sub:my_unit", "lib")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "my_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write("# implementation component\n\nimports: //dep/pkg:dep\n")

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            loader.load_manifest(node)

            node_def = self.storage.get_node_definition(node)
            self.assertIsNotNone(node_def)
            assert node_def is not None
            self.assertEqual(
                node_def.task_prompt,
                "Implement my_unit as implementation in pkg/sub/lib/my_unit.py",
            )
            self.assertEqual(
                self.storage.get_source_file(node), "pkg/sub/lib/my_unit.py"
            )

            deps = self.storage.get_dependencies(node)
            dep_nodes = {d.node: d.is_silent for d in deps}
            low_dep = _make_dag_node("//pkg/sub:my_unit", "low")
            other_dep = _make_dag_node("//dep/pkg:dep", "lib")
            self.assertIn(low_dep, dep_nodes)
            self.assertTrue(dep_nodes[low_dep])
            self.assertIn(other_dep, dep_nodes)
            self.assertFalse(dep_nodes[other_dep])

            fb_deps = self.storage.get_feedback_dependencies(node)
            qa_dep = _make_dag_node("//pkg/sub:my_unit", "qa")
            self.assertEqual(fb_deps, {qa_dep})

    def test_retrieve_manifest_assembly_with_assembles(self) -> None:
        """CUJ: Assembly component role evaluating assembles dependencies."""
        node = _make_dag_node("//pkg/sub:asm_unit", "spec_qa")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "asm_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write(
                "# asm_unit assembly component\n\nassembles: part1, //other:part2\n"
            )

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None
            self.assertEqual(manifest.label, "//pkg/sub:asm_unit#spec_qa")
            self.assertEqual(manifest.task_prompt, "Audit spec for asm_unit")
            self.assertFalse(manifest.allows_step_mode)
            self.assertIn("//pkg/sub:asm_unit#high", manifest.dependencies)
            self.assertIn("//pkg/sub:asm_unit#planning", manifest.dependencies)

    def test_load_manifest_inactive_type(self) -> None:
        """CUJ: Loading manifest for inactive component type stores empty NodeDefinition."""
        node = _make_dag_node("//pkg/sub:asm_unit", "lib")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "asm_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write("# asm_unit assembly component\n\nassembles: part1\n")
        # A dependent producer unit that declares the pass-through target as a dependency.
        consumer = _make_dag_node("//pkg/sub:consumer", "lib")
        with open(os.path.join(high_dir, "consumer.md"), "w", encoding="utf-8") as f:
            f.write(
                "# consumer implementation component\n\nimports: //pkg/sub:asm_unit\n"
            )

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            loader.load_manifest(node)

            node_def = self.storage.get_node_definition(node)
            self.assertIsNotNone(node_def)
            assert node_def is not None
            self.assertEqual(node_def.task_prompt, "")

            # Requirement: WHEN synthesizing promptless pass-through node definitions because a unit
            # component type is not active for a role, MUST register the synthesized definitions as
            # graph dependencies that do not propagate changes on the edges that reference them.
            loader.load_manifest(consumer)
            pass_through_edges = [
                dep
                for dep in self.storage.get_dependencies(consumer)
                if dep.node == node and dep.is_silent
            ]
            self.assertEqual(len(pass_through_edges), 1)

    def test_retrieve_manifest_missing_hls(self) -> None:
        """CUJ: When HLS is missing, returns None."""
        node = _make_dag_node("//pkg/sub:no_hls", "lib")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNone(manifest)

    def test_retrieve_manifest_upward_methodology_search(self) -> None:
        """CUJ: Upward search from package directory discovers configuration methodology binding."""
        pkg_dir = os.path.join(self.test_dir, "pkg")
        os.makedirs(os.path.join(pkg_dir, "sub", "high"), exist_ok=True)
        with open(
            os.path.join(pkg_dir, app_info.DEFAULT_CONFIG_FILE), "w", encoding="utf-8"
        ) as f:
            f.write('methodology = "//custom_methodology"\n')

        custom_meth_dir = os.path.join(self.test_dir, "custom_methodology")
        os.makedirs(custom_meth_dir, exist_ok=True)
        custom_toml = """
[roles.lib]
src_pattern = "{unit_dir}/lib/{unit_name}.py"
prompt_template = "CUSTOM PROMPT for {unit_name}"
active_component_types = ["implementation"]
"""
        with open(
            os.path.join(custom_meth_dir, app_info.DEFAULT_ROLES_FILE),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(custom_toml)

        with open(
            os.path.join(pkg_dir, "sub", "high", "custom_unit.md"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write("# custom_unit implementation component\n")

        node = _make_dag_node("//pkg/sub:custom_unit", "lib")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None
            self.assertEqual(manifest.task_prompt, "CUSTOM PROMPT for custom_unit")

    def test_retrieve_manifest_missing_methodology_binding_raises_error(self) -> None:
        """Verifies that missing configuration raises FileNotFoundError without synthetic fallback."""
        os.remove(os.path.join(self.test_dir, app_info.DEFAULT_CONFIG_FILE))
        node = _make_dag_node("//pkg/sub:custom_unit", "lib")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            with self.assertRaises(FileNotFoundError):
                loader.retrieve_manifest(node)

    def test_retrieve_manifest_verification_success_message(self) -> None:
        """CUJ: Formatting verification_success_message with unit_name and unit_dir."""
        toml_content = """
[roles.test]
src_pattern = "{unit_dir}/tests/{unit_name}_test.py"
prompt_template = "Test {unit_name}"
verification_success_message = "{unit_name}_test.py passed static checks in {unit_dir}."
active_component_types = ["implementation"]
"""
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLES_FILE),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(toml_content)

        node = _make_dag_node("//pkg/sub:my_unit", "test")
        high_dir = os.path.join(self.test_dir, "pkg/sub/high")
        os.makedirs(high_dir, exist_ok=True)
        hls_file = os.path.join(high_dir, "my_unit.md")
        with open(hls_file, "w", encoding="utf-8") as f:
            f.write("# implementation component\n\n## Summary\n")

        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None
            self.assertEqual(
                manifest.verification_success_message,
                "my_unit_test.py passed static checks in pkg/sub.",
            )

    def test_retrieve_manifest_from_filepath_and_ignores_failed_scopes(self) -> None:
        """CUJ: File path unit addresses resolve package and unit stems, and .failed scopes are ignored."""
        # Create an unconfigured .failed parts directory
        failed_parts = os.path.join(self.test_dir, "benchmark_99.failed/parts")
        os.makedirs(failed_parts, exist_ok=True)

        # Create a valid parts package
        valid_part = os.path.join(self.test_dir, "my_scope/parts/widget")
        os.makedirs(os.path.join(valid_part, "high"), exist_ok=True)
        with open(
            os.path.join(self.test_dir, "my_scope/parts/autofab.toml"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write('methodology = "//test"\n')
        with open(
            os.path.join(valid_part, "high/widget.md"), "w", encoding="utf-8"
        ) as f:
            f.write("# implementation component\n\n## Summary\n")

        # Pass a filesystem path as unit address
        node = _make_dag_node("my_scope/parts/widget/lib/widget.py", "lib")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None
            self.assertEqual(manifest.label, "//my_scope/parts/widget:widget#lib")

    def test_retrieve_manifest_star_feedback_role_deps(self) -> None:
        """CUJ: star_feedback_role_deps resolves into intra-unit feedback and cross-unit feedback/star deps."""
        toml_content = """
[roles.high]
src_pattern = "{unit_dir}/high/{unit_name}.md"
active_component_types = ["implementation", "assembly", "interface", "external"]

[roles.pretense]
src_pattern = "{unit_dir}/pretense/{unit_name}_pretense.py"
active_component_types = ["implementation", "interface"]

[roles.lib]
src_pattern = "{unit_dir}/lib/{unit_name}.py"
active_component_types = ["implementation"]

[roles.pretense_qa]
star_feedback_role_deps = ["pretense"]
feedback_role_deps = ["lib"]
active_component_types = ["implementation"]
"""
        with open(
            os.path.join(self.test_dir, app_info.DEFAULT_ROLES_FILE),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(toml_content)

        widget_dir = os.path.join(self.test_dir, "pkg/parts/widget")
        os.makedirs(os.path.join(widget_dir, "high"), exist_ok=True)
        with open(
            os.path.join(widget_dir, "high/widget.md"), "w", encoding="utf-8"
        ) as f:
            f.write("# implementation component\n\nimports: gadget\n\n## Summary\n")

        gadget_dir = os.path.join(self.test_dir, "pkg/parts/gadget")
        os.makedirs(os.path.join(gadget_dir, "high"), exist_ok=True)
        with open(
            os.path.join(gadget_dir, "high/gadget.md"), "w", encoding="utf-8"
        ) as f:
            f.write("# implementation component\n\n## Summary\n")

        node = _make_dag_node("//pkg/parts/widget:widget", "pretense_qa")
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            manifest = loader.retrieve_manifest(node)
            self.assertIsNotNone(manifest)
            assert manifest is not None

            fb_labels = [str(lbl) for lbl in manifest.feedback_dependencies]
            star_labels = [str(lbl) for lbl in manifest.star_dependencies]

            self.assertIn("//pkg/parts/widget:widget#pretense", fb_labels)
            self.assertIn("//pkg/parts/widget:widget#lib", fb_labels)
            self.assertIn("//pkg/parts/gadget:gadget#pretense", fb_labels)
            self.assertIn("//pkg/parts/gadget:gadget#pretense", star_labels)

    def test_component_overrides_merged_into_target_manifest(self) -> None:
        from pathlib import Path

        pkg_dir = Path(self.test_dir) / "pkg_override"
        (pkg_dir / "parts" / "widget" / "high").mkdir(parents=True)
        (pkg_dir / "parts" / "widget" / "high" / "widget.md").write_text(
            "# widget interface component\n", encoding="utf-8"
        )
        (pkg_dir / "parts" / "widget" / "high" / "widget_impl.md").write_text(
            "# widget_impl implementation component\nimplements: widget\n",
            encoding="utf-8",
        )
        (pkg_dir / "parts" / app_info.DEFAULT_CONFIG_FILE).write_text(
            'methodology = "//."\n', encoding="utf-8"
        )
        (Path(self.test_dir) / app_info.DEFAULT_ROLES_FILE).write_text(
            '[roles.low]\nsrc_pattern = "{unit_dir}/low/{unit_name}.pyi"\n\n'
            '[roles.lib]\nsrc_pattern = "{unit_dir}/lib/{unit_name}.py"\n\n'
            '[roles.pretense]\n'
            'src_pattern = "{unit_dir}/pretense/{unit_name}_pretense.py"\n'
            'active_component_types = ["interface", "implementation"]\n\n'
            '[roles.pretense.interface]\n'
            'guide = "guides/pretense_intf.md"\n'
            'verify_template = "lint --interface {unit_name}"\n\n'
            '[roles.pretense.implementation]\n'
            'guide = "guides/pretense_impl.md"\n'
            'verify_template = "lint --implementation {unit_name}"\n'
            'silent_cross_role_deps = ["lib"]\n',
            encoding="utf-8",
        )
        with enter_phase("system", registry=self.registry) as scope:
            loader = scope.get_singleton(UvManifestLoader)
            intf_manifest = loader.retrieve_manifest(
                _make_dag_node("//pkg_override/parts/widget:widget", "pretense")
            )
            impl_manifest = loader.retrieve_manifest(
                _make_dag_node("//pkg_override/parts/widget:widget_impl", "pretense")
            )
            assert intf_manifest is not None
            assert impl_manifest is not None
            self.assertEqual(str(intf_manifest.guide_target), "guides/pretense_intf.md")
            self.assertEqual(
                str(intf_manifest.verification_check), "lint --interface widget"
            )
            self.assertEqual(str(impl_manifest.guide_target), "guides/pretense_impl.md")
            self.assertEqual(
                str(impl_manifest.verification_check),
                "lint --implementation widget_impl",
            )

    def test_experiment_conditional_role_disabling_and_deps(self) -> None:
        from pathlib import Path
        from support.lib import experiments

        pkg_dir = Path(self.test_dir) / "pkg_exp"
        (pkg_dir / "parts" / "widget" / "high").mkdir(parents=True)
        (pkg_dir / "parts" / "widget" / "high" / "widget.md").write_text(
            "# widget implementation component\n", encoding="utf-8"
        )
        (pkg_dir / "parts" / app_info.DEFAULT_CONFIG_FILE).write_text(
            'methodology = "//."\n', encoding="utf-8"
        )
        (Path(self.test_dir) / app_info.DEFAULT_ROLES_FILE).write_text(
            '[roles.lib]\nsrc_pattern = "{unit_dir}/lib/{unit_name}.py"\n\n'
            '[roles.test]\nsrc_pattern = "{unit_dir}/tests/{unit_name}_test.py"\n\n'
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
            'silent_role_deps = []\n',
            encoding="utf-8",
        )
        try:
            experiments.set_active_experiments({"skip_spec_qa"})
            with enter_phase("system", registry=self.registry) as scope:
                loader = scope.get_singleton(UvManifestLoader)
                qa_manifest = loader.retrieve_manifest(
                    _make_dag_node("//pkg_exp/parts/widget:widget", "qa")
                )
                spec_qa_manifest = loader.retrieve_manifest(
                    _make_dag_node("//pkg_exp/parts/widget:widget", "test_spec_qa")
                )
                assert qa_manifest is not None
                self.assertEqual(qa_manifest.silent_dependencies, ())
                self.assertIsNone(spec_qa_manifest)
        finally:
            experiments.set_active_experiments(None)


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-10-11T05:58:39Z
# CHANGE: Assert the synthesized promptless pass-through definition is registered as a non-propagating edge where the dependent producer declares it
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

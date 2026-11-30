#!/usr/bin/env python3
"""pretense_lint_test.py — Unit tests for pretense scaffolding and lint verification."""

from __future__ import annotations

import ast
import os
import sys
import tempfile
import unittest


def find_repo_root() -> str:
    ws = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
    if ws and os.path.isdir(os.path.join(ws, "autofab_py")):
        return ws
    cur = os.path.abspath(os.path.dirname(__file__))
    while cur and cur != os.path.dirname(cur):
        if os.path.isdir(os.path.join(cur, "autofab_py")):
            return cur
        cur = os.path.dirname(cur)
    return os.getcwd()


REPO_ROOT = find_repo_root()
for p in [
    REPO_ROOT,
    os.path.join(REPO_ROOT, "autofab_py"),
    os.path.join(REPO_ROOT, "autofab_py", "support", "lib"),
]:
    if p not in sys.path and os.path.isdir(p):
        sys.path.insert(0, p)

from autofab_py.support.lib.build_lint_common import (
    check_no_top_level_probes,
    check_test_imports,
)
from autofab_py.support.lib.pretense_lint import (
    _resolve_lib_dir_and_pkg,
    is_uninitialized_pretense_module,
    check_interface_transition_coverage,
    check_lifted_expr_usage,
    check_multi_interface_inheritance,
    check_multi_transition_disambiguation,
    check_no_assert_raises,
    check_no_call_target_in_interface,
    check_no_direct_real_access,
    check_no_direct_sm_access_in_real_tests,
    check_no_domain,
    check_domain_call_purity,
    check_no_state_fixture_pool,
    check_no_inner_call_in_assert,
    check_no_domain_any,
    check_no_local_exception_class,
    check_no_module_level_sut,
    check_no_violating_in_interface,
    check_unbound_initial_state_factory,
    check_setup_super_order,
    check_no_super_in_impl_inner,
    check_impl_allowed_classes_only,
    check_terminal_violating,
    check_no_pre_seeding,
    check_no_raise_in_state_machine,
    check_no_raises_for_errors,
    check_no_raises_in_test_cases,
    check_no_relative_parent_imports,
    check_no_scaffold_placeholders,
    check_pretense_imports,
    check_pretense_next_transition,
    check_pretense_structure,
    check_require_env_sticks_to_exception,
    check_require_sticks_to_error,
    check_violating_sticks_to_error,
    check_impl_env_state_bindings,
    check_pretense_target_internals,
    check_transition_protocol_properties,
    generate_pretense_scaffold,
    is_uninitialized_pretense_module,
)


class PretenseLintTest(unittest.TestCase):
    def test_single_service_scaffold(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pyi", delete=False) as f:
            f.write(
                "from support.lib.lifecycle import Singleton, system\n\n"
                "class SingleService:\n"
                "    def do_work(self, item_id: str, count: int = 1) -> bool: ...\n"
            )
            pyi_path = f.name
        try:
            scaffold = generate_pretense_scaffold(
                pyi_path=pyi_path,
                stem="single_service_impl_pretense",
                impl_stem="single_service_impl",
                lib_pkg="my_pkg",
            )
            # Must parse without syntax errors
            tree = ast.parse(scaffold)
            self.assertEqual(len(check_pretense_structure(tree)), 0)
            self.assertEqual(len(check_pretense_imports(scaffold)), 0)
            self.assertIn("class SingleServiceState:", scaffold)
            self.assertIn("def make_single_service_fake(", scaffold)
            self.assertIn("def make_sut() -> SingleService:", scaffold)
            self.assertIn("@transition(SingleService.do_work)", scaffold)
            self.assertIn('Domain.required("item_id")', scaffold)
            self.assertIn('Domain.required("count")', scaffold)
            self.assertIn("_unimplemented_transition", scaffold)
            self.assertIn("self.fail(", scaffold)
            # Scaffold placeholders must be detected by check_no_scaffold_placeholders
            placeholders = check_no_scaffold_placeholders(tree)
            self.assertTrue(len(placeholders) > 0)
            self.assertTrue(any("Domain.required" in p for p in placeholders))
            self.assertTrue(any("_unimplemented_transition" in p for p in placeholders))
            self.assertTrue(any("self.fail" in p for p in placeholders))
            self.assertTrue(is_uninitialized_pretense_module(scaffold))
        finally:
            os.unlink(pyi_path)

    def test_scaffold_uses_domain_required_for_ambiguous_params(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pyi", delete=False) as f:
            f.write(
                "from typing import Any\n"
                "from support.lib.lifecycle import Singleton, system\n\n"
                "class MysteryService:\n"
                "    def process_data(self, opaque_blob: Any, custom_spec: dict[str, Any]) -> None: ...\n"
            )
            pyi_path = f.name
        try:
            scaffold = generate_pretense_scaffold(
                pyi_path=pyi_path,
                stem="mystery_service_impl_pretense",
                impl_stem="mystery_service_impl",
                lib_pkg="my_pkg",
            )
            tree = ast.parse(scaffold)
            self.assertEqual(len(check_pretense_structure(tree)), 0)
            self.assertEqual(len(check_pretense_imports(scaffold)), 0)
            self.assertIn('Domain.required("opaque_blob")', scaffold)
            self.assertIn('Domain.required("custom_spec")', scaffold)
            self.assertNotIn("val_opaque_blob_a", scaffold)
            self.assertNotIn("val_custom_spec_a", scaffold)
        finally:
            os.unlink(pyi_path)

    def test_multi_service_aggregate_scaffold(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pyi", delete=False) as f:
            f.write(
                "from support.lib.lifecycle import Singleton, system\n\n"
                "class ServiceAlpha:\n"
                "    def step_a(self, node_id: str) -> None: ...\n\n"
                "class ServiceBeta:\n"
                "    def step_b(self, flag: bool = True) -> int: ...\n\n"
                "class ServiceError(Exception):\n"
                "    pass\n"
            )
            pyi_path = f.name
        try:
            scaffold = generate_pretense_scaffold(
                pyi_path=pyi_path,
                stem="pipeline_engine_impl_pretense",
                impl_stem="pipeline_engine_impl",
                lib_pkg="pipeline_pkg",
            )
            tree = ast.parse(scaffold)
            self.assertEqual(len(check_pretense_structure(tree)), 0)
            self.assertEqual(len(check_pretense_imports(scaffold)), 0)

            # Both services must be imported, error class excluded from transitions
            self.assertIn(
                "from pipeline_pkg.pipeline_engine_impl import ServiceAlpha, ServiceBeta, __initialize__",
                scaffold,
            )
            self.assertNotIn("@proto.transition(ServiceError", scaffold)

            # Transitions for both services
            self.assertIn("@transition(ServiceAlpha.step_a)", scaffold)
            self.assertIn("@transition(ServiceBeta.step_b)", scaffold)

            # Multi-service fakes factory
            self.assertIn("def make_pipeline_engine_fakes(", scaffold)
            self.assertIn("Tuple[ServiceAlpha, ServiceBeta]", scaffold)

            # Aggregate SUT
            self.assertIn("class PipelineEngineSUT:", scaffold)
            self.assertIn("tier = system", scaffold)
            self.assertIn('self.__dict__["_services"] = ()', scaffold)
            self.assertIn("def make_sut() -> PipelineEngineSUT:", scaffold)
        finally:
            os.unlink(pyi_path)

    def test_uninitialized_module_detection(self) -> None:
        self.assertTrue(is_uninitialized_pretense_module(""))
        self.assertTrue(is_uninitialized_pretense_module("# empty comment\n"))
        self.assertTrue(
            is_uninitialized_pretense_module(
                "from __future__ import annotations\n<TargetClass>"
            )
        )
        # Valid module
        valid_code = (
            "from dataclasses import dataclass\n"
            "import unittest\n"
            "@dataclass\n"
            "class DummyState:\n"
            "    pass\n"
            "class TestDummy(unittest.TestCase):\n"
            "    pass\n"
        )
        self.assertFalse(is_uninitialized_pretense_module(valid_code))

    def test_residual_notbound_sentinel_detected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext, NotBound\n"
            "@dataclass\n"
            "class DummyState:\n"
            "    initialized: bool = True\n"
            "class DummyMachine(StateMachine[DummyState]):\n"
            "    @transition('do_action')\n"
            "    def do_action(self, ctx: TransitionContext[Any, [], Any]) -> None:\n"
            "        ctx.returns(lambda: NotBound)\n"
            "class TestDummyUnit(unittest.TestCase):\n"
            "    def test_stub(self) -> None:\n"
            "        self.assertNotEqual('dummy', NotBound)\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("returns sentinel 'NotBound'", output)
                self.assertIn("asserts on sentinel 'NotBound'", output)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_multi_transition_disambiguation_detected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext, Domain\n"
            "@dataclass\n"
            "class SvcState:\n"
            "    initialized: bool = True\n"
            "class SvcProto:\n"
            "    def compute(self, x: int) -> int: ...\n"
            "class SvcMachine(StateMachine[SvcState]):\n"
            "    @transition(SvcProto.compute)\n"
            "    def compute_1(self, ctx: TransitionContext[Any, [int], int]) -> None:\n"
            "        ctx.requires(lambda check: check(self.state.initialized, 'init'))\n"
            "        ctx.arguments(x=Domain(strategy=lambda: 1, validator=lambda x: True))\n"
            "        ctx.returns(lambda x: 1)\n"
            "    @transition(SvcProto.compute)\n"
            "    def compute_2(self, ctx: TransitionContext[Any, [int], int]) -> None:\n"
            "        ctx.requires(lambda check: check(self.state.initialized, 'init'))\n"
            "        ctx.arguments(x=Domain(strategy=lambda: 2, validator=lambda x: True))\n"
            "        ctx.returns(lambda x: 2)\n"
            "class TestSvcUnit(unittest.TestCase):\n"
            "    pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("Multiple transitions for 'SvcProto.compute'", output)
                self.assertIn(
                    "undifferentiated preconditions and argument recognizers", output
                )
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_multi_transition_differentiated_permitted(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, Domain\n"
            "@dataclass\n"
            "class SvcState:\n"
            "    initialized: bool = True\n"
            "class SvcProto:\n"
            "    def compute(self, x: int) -> int: ...\n"
            "class SvcMachine(StateMachine[SvcState]):\n"
            "    @transition(SvcProto.compute)\n"
            "    def compute_pos(self, x: int) -> None:\n"
            "        ret = self.inner_compute_pos(x)\n"
            "        assert ret is not None\n"
            "    def inner_compute_pos(self, x: int) -> int:\n"
            "        return x\n"
            "    @transition(SvcProto.compute)\n"
            "    def compute_neg(self, x: int) -> None:\n"
            "        ret = self.inner_compute_neg(x)\n"
            "        assert ret is not None\n"
            "    def inner_compute_neg(self, x: int) -> int:\n"
            "        return -x\n"
            "class TestSvcUnit(unittest.TestCase):\n"
            "    pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            good_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", good_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("PN_STRICT_1_TO_1", output)
        finally:
            if os.path.exists(good_path):
                os.remove(good_path)

    def test_state_machine_instantiating_target_service_detected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext\n"
            "@dataclass\n"
            "class MyState:\n"
            "    initialized: bool = True\n"
            "class MyService:\n"
            "    def do_work(self) -> None: ...\n"
            "class MyMachine(StateMachine[MyState]):\n"
            "    @transition(MyService.do_work)\n"
            "    def do_work(self, ctx: TransitionContext[Any, [], Any]) -> None:\n"
            "        ctx.arguments()\n"
            "        def _returns():\n"
            "            svc = MyService()\n"
            "            return svc.do_work()\n"
            "        ctx.returns(_returns)\n"
            "class TestMyUnit(unittest.TestCase):\n"
            "    pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("instantiates target service 'MyService'", output)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_state_machine_algorithmic_solver_detected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext\n"
            "@dataclass\n"
            "class MyState:\n"
            "    initialized: bool = True\n"
            "class MyService:\n"
            "    def solve_problem(self) -> bool: ...\n"
            "class MyMachine(StateMachine[MyState]):\n"
            "    def _model_solve(self) -> bool:\n"
            "        def backtrack() -> bool:\n"
            "            return True\n"
            "        return backtrack()\n"
            "    @transition(MyService.solve_problem)\n"
            "    def solve_problem(self, ctx: TransitionContext[Any, [], Any]) -> None:\n"
            "        ctx.arguments()\n"
            "        ctx.returns(lambda: self._model_solve())\n"
            "class TestMyUnit(unittest.TestCase):\n"
            "    pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("defines nested algorithmic function 'backtrack'", output)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_state_machine_while_in_transition_detected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext\n"
            "@dataclass\n"
            "class MyState:\n"
            "    initialized: bool = True\n"
            "class MyService:\n"
            "    def poll(self) -> None: ...\n"
            "class MyMachine(StateMachine[MyState]):\n"
            "    @transition(MyService.poll)\n"
            "    def poll(self, ctx: TransitionContext[Any, [], Any]) -> None:\n"
            "        while True:\n"
            "            break\n"
            "class TestMyUnit(unittest.TestCase):\n"
            "    pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("contains a while loop", output)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_target_internals_private_member_access(self) -> None:
        code = (
            "import unittest\n"
            "class VersionEngine:\n"
            "    def parse_version(self, text: str) -> None: ...\n"
            "class TestSemver(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.versionengine = VersionEngine()\n"
            "    def test_internal(self) -> None:\n"
            "        self.versionengine._is_version_like_token('*')\n"
            "    def test_class_internal(self) -> None:\n"
            "        VersionEngine._expand_wildcard('x')\n"
            "    def test_local_internal(self) -> None:\n"
            "        engine = VersionEngine()\n"
            "        engine._parse_version_token('abc')\n"
        )
        tree = ast.parse(code)
        pyi_elems = {
            "classes": [
                {
                    "name": "VersionEngine",
                    "methods": [{"name": "parse_version", "args": ["text"]}],
                    "properties": [],
                }
            ]
        }
        errs = check_pretense_target_internals(tree, "test_pretense.py", pyi_elems)
        self.assertEqual(len(errs), 3)
        self.assertTrue(any("_is_version_like_token" in e for e in errs))
        self.assertTrue(any("_expand_wildcard" in e for e in errs))
        self.assertTrue(any("_parse_version_token" in e for e in errs))

    def test_target_internals_reflection_forbidden(self) -> None:
        code = (
            "import unittest\n"
            "class VersionEngine:\n"
            "    def parse_version(self, text: str) -> None: ...\n"
            "class TestSemver(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.versionengine = VersionEngine()\n"
            "    def test_reflection_on_class(self) -> None:\n"
            "        fn = getattr(VersionEngine, 'some_method')\n"
            "    def test_reflection_on_instance(self) -> None:\n"
            "        fn = getattr(self.versionengine, 'some_method')\n"
            "    def test_permitted_patterns(self) -> None:\n"
            "        # self._helper is allowed\n"
            "        self._my_test_helper()\n"
            "        # public method call is allowed\n"
            "        self.versionengine.parse_version('1.0.0')\n"
            "    def _my_test_helper(self) -> None: pass\n"
        )
        tree = ast.parse(code)
        pyi_elems = {
            "classes": [
                {
                    "name": "VersionEngine",
                    "methods": [{"name": "parse_version", "args": ["text"]}],
                    "properties": [],
                }
            ]
        }
        errs = check_pretense_target_internals(tree, "test_pretense.py", pyi_elems)
        self.assertEqual(len(errs), 2)
        self.assertTrue(any("target class 'VersionEngine'" in e for e in errs))
        self.assertTrue(any("target instance 'self.versionengine'" in e for e in errs))

    def test_lifted_expr_usage_lint(self) -> None:
        bad_code = (
            "from dataclasses import dataclass\n"
            "from pretense import Domain, Expr, StateMachine, TransitionContext, transition\n"
            "@dataclass\n"
            "class RegState:\n"
            "    items: list[str]\n"
            "class Reg:\n"
            "    def add(self, k: str) -> bool: ...\n"
            "class RegSM(StateMachine[RegState]):\n"
            "    @transition(Reg.add)\n"
            "    def add_ok(self, k: Expr[str], ret: Expr[bool], ctx: TransitionContext[Reg]) -> None:\n"
            "        k.constrain(Domain.string(min_size=1))\n"
            "        raw_k = k.value()\n"
            "        self.state.items.append(raw_k)\n"
            "        ret.constrain(True)\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_lifted_expr_usage(bad_tree, "reg_pretense.py")
        self.assertEqual(len(errs), 2)
        self.assertTrue(
            any(
                "calls 'k.value()' outside 'if ctx.updates:', 'if ctx.target:'" in e
                for e in errs
            )
        )
        self.assertTrue(
            any("mutates 'self.state' outside 'if ctx.updates:'" in e for e in errs)
        )

        good_code = (
            "from dataclasses import dataclass\n"
            "from pretense import Domain, Expr, StateMachine, TransitionContext, transition\n"
            "@dataclass\n"
            "class RegState:\n"
            "    items: list[str]\n"
            "class Reg:\n"
            "    def add(self, k: str) -> bool: ...\n"
            "class RegSM(StateMachine[RegState]):\n"
            "    @transition(Reg.add)\n"
            "    def add_ok(self, k: Expr[str], ret: Expr[bool], ctx: TransitionContext[Reg]) -> None:\n"
            "        k.constrain(Domain.string(min_size=1))\n"
            "        ret.constrain(True)\n"
            "        if ctx.updates:\n"
            "            self.state.items.append(k.value())\n"
            "        if ctx.target:\n"
            "            ctx.check(k.value() in self.state.items)\n"
        )
        good_tree = ast.parse(good_code)
        self.assertEqual(check_lifted_expr_usage(good_tree, "reg_pretense.py"), [])

    def test_lifted_multi_transition_disambiguation_and_interface_impl_structure(
        self,
    ) -> None:
        iface_code = (
            "from dataclasses import dataclass\n"
            "from pretense import Domain, StateMachine, transition\n"
            "@dataclass\n"
            "class RegState:\n"
            "    items: set[str]\n"
            "class Reg:\n"
            "    def add(self, k: str) -> bool: ...\n"
            "class RegSM(StateMachine[RegState]):\n"
            "    @transition(Reg.add)\n"
            "    def add(self, k: str) -> None:\n"
            "        ret = self.inner_add(k)\n"
            "        assert ret is not None\n"
            "    def inner_add(self, k: str) -> bool: return True\n"
        )
        iface_tree = ast.parse(iface_code)
        self.assertFalse(is_uninitialized_pretense_module(iface_code))
        self.assertEqual(
            check_pretense_structure(iface_tree, "parts/reg/pretense/reg_pretense.py"),
            [],
        )
        self.assertEqual(
            check_multi_transition_disambiguation(
                iface_tree, "parts/reg/pretense/reg_pretense.py"
            ),
            [],
        )

        impl_code = (
            "import unittest\n"
            "from pretense.compiler import compile_hypothesis_test_case\n"
            "class TestRegImplReal(unittest.TestCase):\n"
            "    def test_scenario(self) -> None:\n"
            "        pass\n"
            "RegFuzzTest = compile_hypothesis_test_case(proto=None, sut_factory=lambda: None, initial_state_factory=lambda: None)\n"
        )
        impl_tree = ast.parse(impl_code)
        self.assertFalse(is_uninitialized_pretense_module(impl_code))
        self.assertEqual(
            check_pretense_structure(
                impl_tree, "parts/reg_impl/pretense/reg_impl_pretense.py"
            ),
            [],
        )

    def test_disallowed_relative_parent_imports(self) -> None:
        bad_code = (
            "from __future__ import annotations\n"
            "from ..lib.ring_buffer import RingBuffer, BufferEmptyError\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_no_relative_parent_imports(
            "parts/ring_buffer/pretense/ring_buffer_pretense.py", bad_tree
        )
        self.assertEqual(len(errs), 1)
        self.assertIn("prohibited relative parent import '..lib.ring_buffer'", errs[0])

        good_code = (
            "from __future__ import annotations\n"
            "from . import peer_pretense\n"
            "from my_pkg.parts.ring_buffer.lib.ring_buffer import RingBuffer, BufferEmptyError\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_no_relative_parent_imports(
            "parts/ring_buffer/pretense/ring_buffer_pretense.py", good_tree
        )
        self.assertEqual(good_errs, [])

    def test_type_ignore_rejected_in_pretense_lint(self) -> None:
        import subprocess

        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(
                "import unittest\n"
                "from pretense.compiler import compile_hypothesis_test_case\n"
                "class TestFooReal(unittest.TestCase):\n"
                "    def test_scenario(self) -> None:\n"
                "        x = 1  # type: ignore[attr-defined]\n"
                "FooFuzzTest = compile_hypothesis_test_case(proto=None, sut_factory=lambda: None, initial_state_factory=lambda: None)\n"
            )
            f_path = f.name
        try:
            lint_mod = os.path.join(
                REPO_ROOT, "autofab_py", "support", "lib", "pretense_lint.py"
            )
            res = subprocess.run(
                [sys.executable, lint_mod, f_path], capture_output=True, text=True
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("'# type: ignore' is prohibited", res.stderr)
        finally:
            if os.path.exists(f_path):
                os.remove(f_path)

    def test_bare_lib_import_rejected(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as td:
            parts_dir = os.path.join(td, "parts", "foo")
            lib_dir = os.path.join(parts_dir, "lib")
            pretense_dir = os.path.join(parts_dir, "pretense")
            os.makedirs(lib_dir, exist_ok=True)
            os.makedirs(pretense_dir, exist_ok=True)
            # Create dummy autofab.toml and cleanroom.toml at root
            with open(os.path.join(td, "autofab.toml"), "w") as f:
                f.write("# dummy\n")
            with open(os.path.join(lib_dir, "foo_impl.py"), "w") as f:
                f.write("class Foo: pass\n")
            pret_path = os.path.join(pretense_dir, "foo_impl_pretense.py")
            with open(pret_path, "w") as f:
                f.write(
                    "import unittest\n"
                    "from lib.foo_impl import Foo\n"
                    "from pretense.compiler import compile_hypothesis_test_case\n"
                    "class TestFooReal(unittest.TestCase):\n"
                    "    def test_scenario(self) -> None:\n"
                    "        self.assertIsNotNone(Foo)\n"
                    "FooFuzzTest = compile_hypothesis_test_case(proto=None, sut_factory=lambda: None, initial_state_factory=lambda: None)\n"
                )
            lint_mod = os.path.join(
                REPO_ROOT, "autofab_py", "support", "lib", "pretense_lint.py"
            )
            res = subprocess.run(
                [
                    sys.executable,
                    lint_mod,
                    pret_path,
                    "--lib-pkg",
                    os.path.join(parts_dir, "lib"),
                ],
                capture_output=True,
                text=True,
                cwd=td,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("bare 'lib' imports are disallowed", res.stderr)

    def test_uncalled_expr_value_rejected(self) -> None:
        code = (
            "from pretense import Expr, TransitionContext, transition\n"
            "class S:\n"
            "    @transition\n"
            "    def step(self, capacity: Expr[int], ret: Expr[None], ctx: TransitionContext) -> None:\n"
            "        if capacity.value > 0:\n"
            "            pass\n"
        )
        tree = ast.parse(code)
        errs = check_lifted_expr_usage(tree, "dummy.py")
        self.assertTrue(len(errs) > 0)
        self.assertTrue(
            any("references 'capacity.value' as an attribute" in e for e in errs)
        )

    def test_protocol_property_transition_rejected(self) -> None:
        code = (
            "from pretense import transition\n"
            "class ProtoSM:\n"
            "    @transition(MyProto.capacity)\n"
            "    def prop_capacity(self) -> None:\n"
            "        pass\n"
        )
        tree = ast.parse(code)
        pyi_elem = {
            "classes": [
                {
                    "name": "MyProto",
                    "is_protocol": True,
                    "properties": ["capacity"],
                    "methods": [],
                }
            ]
        }
        errs = check_transition_protocol_properties(tree, "dummy.py", pyi_elem)
        self.assertEqual(len(errs), 1)
        self.assertIn(
            "accesses property 'capacity' on Protocol class 'MyProto'", errs[0]
        )
        self.assertIn("Use '@transition(name=\"capacity\")' instead", errs[0])

    def test_self_target_in_transition_rejected(self) -> None:
        tree = ast.parse(
            "from pretense import transition\n"
            "class SM:\n"
            "    @transition('op')\n"
            "    def op(self, ret, ctx) -> None:\n"
            "        if ctx.target:\n"
            "            print(self.target.size)\n"
        )
        errors = check_lifted_expr_usage(tree, "dummy_pretense.py")
        self.assertTrue(any("references 'self.target'" in e for e in errors))

    def test_state_mutation_inside_lambda_rejected(self) -> None:
        tree = ast.parse(
            "from pretense import transition\n"
            "class SM:\n"
            "    @transition('op')\n"
            "    def op(self, ret, ctx) -> None:\n"
            "        ret.constrain(lambda: self.state.items.popitem(last=False))\n"
        )
        errors = check_lifted_expr_usage(tree, "dummy_pretense.py")
        self.assertTrue(
            any("mutates 'self.state' outside 'if ctx.updates:'" in e for e in errors)
        )

    def test_pretense_next_linear_transition_lint(self) -> None:
        valid_code = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    require(self.state.initialized)\n"
            "    require_arg(x, Domain.range(1, 10), preferred=[5])\n"
            "    self.state.x = x\n"
            "    ret: int = self.inner_method(x)\n"
            "    assert ret == x\n"
        )
        tree = ast.parse(valid_code)
        fn_node = tree.body[0]
        assert isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef))
        self.assertEqual(len(check_pretense_next_transition(fn_node, "test.py")), 0)

        # PN009_REQUIRE_PURITY: sut_state(...) is allowed in require(), sut(...) is rejected
        valid_sut_state_code = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    require(bool(sut_state(TaskQueueState).pending), WorkerError)\n"
            "    ret: int = self.inner_method(x)\n"
            "    assert ret == x\n"
        )
        fn_sut_state = ast.parse(valid_sut_state_code).body[0]
        assert isinstance(fn_sut_state, (ast.FunctionDef, ast.AsyncFunctionDef))
        self.assertEqual(len(check_pretense_next_transition(fn_sut_state, "test.py")), 0)

        bad_sut_code = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    require(bool(sut().pending), WorkerError)\n"
            "    ret: int = self.inner_method(x)\n"
            "    assert ret == x\n"
        )
        fn_bad_sut = ast.parse(bad_sut_code).body[0]
        assert isinstance(fn_bad_sut, (ast.FunctionDef, ast.AsyncFunctionDef))
        sut_errs = check_pretense_next_transition(fn_bad_sut, "test.py")
        self.assertTrue(any("PN009_REQUIRE_PURITY" in e for e in sut_errs))

        # PN_IFACE_INNER_TRANSITION_REQUIRED: missing inner transition call
        bad_no_inner = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    ret = x\n"
        )
        tree = ast.parse(bad_no_inner)
        fn_node_bad_no_inner = tree.body[0]
        assert isinstance(fn_node_bad_no_inner, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(fn_node_bad_no_inner, "test.py")
        self.assertTrue(any("PN_IFACE_INNER_TRANSITION_REQUIRED" in e for e in errs))

        # PN008: Default parameter rejected
        bad_default = (
            "@transition(Target.method)\n"
            "def method(self, x: int = 1) -> None:\n"
            "    ret = self.inner_method(x)\n"
        )
        tree = ast.parse(bad_default)
        fn_node_bad_default = tree.body[0]
        assert isinstance(fn_node_bad_default, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(fn_node_bad_default, "test.py")
        self.assertTrue(any("PN008_NO_DEFAULT_ARGUMENTS" in e for e in errs))

        # PN003: Target parameter prohibited
        bad_target = (
            "@transition(Target.method)\n"
            "def method(self, target: Target, x: int) -> None:\n"
            "    ret = self.inner_method(x)\n"
        )
        tree = ast.parse(bad_target)
        fn_node_bad_target = tree.body[0]
        assert isinstance(fn_node_bad_target, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(fn_node_bad_target, "test.py")
        self.assertTrue(any("PN003_NO_TARGET_PARAM" in e for e in errs))

        # PRE_LINT_NO_LEGACY_ENSURE: ensure rejected
        bad_ensure = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    ret = self.inner_method(x)\n"
            "    ensure(ret == x)\n"
        )
        tree = ast.parse(bad_ensure)
        fn_node_bad_ensure = tree.body[0]
        assert isinstance(fn_node_bad_ensure, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(fn_node_bad_ensure, "test.py")
        self.assertTrue(any("PRE_LINT_NO_LEGACY_ENSURE" in e for e in errs))

        # PRE_LINT_NO_LEGACY_ENSURE_RET: ensure_ret rejected
        bad_ensure_ret = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    ret: int = ensure_ret(x)\n"
        )
        tree = ast.parse(bad_ensure_ret)
        fn_node_bad_ret = tree.body[0]
        assert isinstance(fn_node_bad_ret, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(fn_node_bad_ret, "test.py")
        self.assertTrue(any("PRE_LINT_NO_LEGACY_ENSURE_RET" in e for e in errs))

        # PN_IMPL_NO_REQUIRE_ARG: require_arg in impl pseudo-SM rejected
        bad_impl_req_arg = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    require_arg(x, Domain.integers())\n"
            "    ret = call_target(Target.method(x))\n"
        )
        tree = ast.parse(bad_impl_req_arg)
        fn_node_bad_impl = tree.body[0]
        assert isinstance(fn_node_bad_impl, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(
            fn_node_bad_impl, "test_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_IMPL_NO_REQUIRE_ARG" in e for e in errs))

        # PN_IMPL_CALL_TARGET_ARG_REQUIRED: zero-argument call_target() rejected
        bad_impl_zero_arg = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    ret = call_target()\n"
        )
        tree = ast.parse(bad_impl_zero_arg)
        fn_node_zero_arg = tree.body[0]
        assert isinstance(fn_node_zero_arg, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(
            fn_node_zero_arg, "test_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_IMPL_CALL_TARGET_ARG_REQUIRED" in e for e in errs))

        # PN_SUT_ARG_REQUIRED: zero-argument sut() rejected
        bad_sut_zero_arg = (
            "@transition(Target.method)\n"
            "def method(self, x: int) -> None:\n"
            "    target = sut()\n"
            "    ret = call_target(target.method(x))\n"
        )
        tree = ast.parse(bad_sut_zero_arg)
        fn_node_sut_zero_arg = tree.body[0]
        assert isinstance(fn_node_sut_zero_arg, (ast.FunctionDef, ast.AsyncFunctionDef))
        errs = check_pretense_next_transition(
            fn_node_sut_zero_arg, "test_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_SUT_ARG_REQUIRED" in e for e in errs))

        # PN_IMPL_NO_REQUIRE_ARG_IMPORT: importing require_arg in impl pretense rejected
        bad_impl_import = (
            "from pretense import StateMachine, call_target, require_arg\n"
        )
        errs = check_pretense_imports(
            bad_impl_import, is_impl=True, file_path="test_impl_pretense.py"
        )
        self.assertTrue(any("PN_IMPL_NO_REQUIRE_ARG_IMPORT" in e for e in errs))

        # Interface SM imports and require_arg are valid
        valid_iface_import = (
            "from pretense import StateMachine, require_arg\n"
        )
        self.assertEqual(
            len(check_pretense_imports(valid_iface_import, is_impl=False)), 0
        )

        # ensure_ret import is rejected in interface
        bad_iface_import = (
            "from pretense import StateMachine, ensure_ret\n"
        )
        errs = check_pretense_imports(bad_iface_import, is_impl=False)
        self.assertTrue(any("PN_NO_LEGACY_IMPORT" in e for e in errs))

    def test_banned_skips_rejected(self) -> None:
        from autofab_py.support.lib.build_lint_common import check_banned_skips

        code_skip_unless = (
            "import unittest\n"
            "@unittest.skipUnless(False, 'not available')\n"
            "class MyTest(unittest.TestCase):\n"
            "    def test_foo(self) -> None:\n"
            "        pass\n"
        )
        errs = check_banned_skips(
            "dummy_test.py",
            tree=ast.parse(code_skip_unless),
            error_code="PRE_LINT_NO_SKIP",
        )
        self.assertEqual(len(errs), 1)
        self.assertIn("PRE_LINT_NO_SKIP", errs[0])
        self.assertIn("unittest.skipUnless", errs[0])

        code_setattr = "setattr(MyTest, '__unittest_skip__', True)\n"
        errs = check_banned_skips(
            "dummy_test.py", tree=ast.parse(code_setattr), error_code="PRE_LINT_NO_SKIP"
        )
        self.assertEqual(len(errs), 1)
        self.assertIn("PRE_LINT_NO_SKIP", errs[0])
        self.assertIn("__unittest_skip__", errs[0])

        code_skip_call = "def test_bar():\n    pytest.skip('not implemented')\n"
        errs = check_banned_skips(
            "dummy_test.py",
            tree=ast.parse(code_skip_call),
            error_code="PRE_LINT_NO_SKIP",
        )
        self.assertEqual(len(errs), 1)
        self.assertIn("PRE_LINT_NO_SKIP", errs[0])
        self.assertIn("pytest.skip", errs[0])

    def test_impl_pseudo_state_machine_no_state_mutation(self) -> None:
        code_mutating = (
            "from pretense import call_target, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    def inner_push(self, item: str) -> None:\n"
            "        target = sut(Target)\n"
            "        ret = call_target(target.push(item))\n"
            "        self.state.items.append(item)\n"
            "        return ret\n"
        )
        tree = ast.parse(code_mutating)
        errs = check_lifted_expr_usage(tree, "dummy_impl_pretense.py", is_impl=True)
        self.assertTrue(any("PN_IMPL_NO_STATE_MUTATION" in e for e in errs))

        code_non_mutating = (
            "from pretense import call_target, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    def inner_push(self, item: str) -> None:\n"
            "        target = sut(Target)\n"
            "        ret = call_target(target.push(item))\n"
            "        assert ret is None\n"
            "        return ret\n"
        )
        tree_clean = ast.parse(code_non_mutating)
        errs_clean = check_lifted_expr_usage(
            tree_clean, "dummy_impl_pretense.py", is_impl=True
        )
        self.assertFalse(any("PN_IMPL_NO_STATE_MUTATION" in e for e in errs_clean))
        self.assertEqual(len(errs_clean), 0)

    def test_impl_pseudo_state_machine_no_outer_transition(self) -> None:
        # 1. Prohibit @transition decorator in impl pseudo-SM
        code_with_trans = (
            "from pretense import transition, call_target, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    @transition(Target.push)\n"
            "    def push(self, item: str) -> None:\n"
            "        target = sut(Target)\n"
            "        ret = call_target(target.push(item))\n"
            "        return ret\n"
        )
        errs_trans = check_lifted_expr_usage(
            ast.parse(code_with_trans), "dummy_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_IMPL_NO_OUTER_TRANSITION" in e for e in errs_trans))

        # 2. Prohibit overriding outer transitions directly without @transition
        code_override = (
            "from pretense import call_target, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    def push(self, item: str) -> None:\n"
            "        target = sut(Target)\n"
            "        ret = call_target(target.push(item))\n"
            "        return ret\n"
        )
        errs_override = check_lifted_expr_usage(
            ast.parse(code_override), "dummy_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_IMPL_NO_OUTER_TRANSITION" in e for e in errs_override))

        # 3. Prohibit importing 'transition' in impl pretense module
        code_import_trans = "from pretense import call_target, sut, transition\n"
        import_errs = check_pretense_imports(
            code_import_trans, is_impl=True, file_path="dummy_impl_pretense.py"
        )
        self.assertTrue(any("PN_IMPL_NO_TRANSITION_IMPORT" in e for e in import_errs))

        # 4. Prohibit require() in inner transition
        code_require = (
            "from pretense import call_target, require, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    def inner_push(self, item: str) -> None:\n"
            "        require(True)\n"
            "        target = sut(Target)\n"
            "        return call_target(target.push(item))\n"
        )
        errs_require = check_lifted_expr_usage(
            ast.parse(code_require), "dummy_impl_pretense.py", is_impl=True
        )
        self.assertTrue(any("PN_IMPL_NO_REQUIRE" in e for e in errs_require))

        # 5. Clean implementation pseudo-SM with inner_* passes cleanly
        code_valid = (
            "from pretense import call_target, sut\n"
            "class DummyImpl(DummyStateMachine):\n"
            "    def inner_push(self, item: str) -> None:\n"
            "        target = sut(Target)\n"
            "        ret = call_target(target.push(item))\n"
            "        assert ret is None\n"
            "        return ret\n"
        )
        errs_valid = check_lifted_expr_usage(
            ast.parse(code_valid), "dummy_impl_pretense.py", is_impl=True
        )
        self.assertEqual(len(errs_valid), 0)

    def test_pre_seeding_with_state_args_rejected(self) -> None:
        code_bad = (
            "def make_sut() -> Allocator:\n"
            "    vault = make_vault_fake(VaultState(balance=1000))\n"
            "    return get_singleton(Allocator)\n"
        )
        errs = check_no_pre_seeding(ast.parse(code_bad), "test.py")
        self.assertTrue(
            any(
                "PRE_LINT_NO_PRE_SEEDING" in e and "passing state arguments" in e
                for e in errs
            )
        )

        code_good = (
            "def make_sut() -> Allocator:\n"
            "    vault = make_vault_fake()\n"
            "    return get_singleton(Allocator)\n"
        )
        errs_good = check_no_pre_seeding(ast.parse(code_good), "test.py")
        self.assertEqual(len(errs_good), 0)

    def test_state_poking_in_test_cases_rejected(self) -> None:
        code_poking_assign = (
            "import unittest\n"
            "class TestTaskWorkerReal(unittest.TestCase):\n"
            "    def test_poke(self) -> None:\n"
            "        self.sm.state.queue_available = False\n"
        )
        errs = check_no_pre_seeding(ast.parse(code_poking_assign), "test.py")
        self.assertTrue(any("PRE_LINT_NO_STATE_POKING" in e for e in errs))

        code_poking_call = (
            "import unittest\n"
            "class TestTaskWorkerReal(unittest.TestCase):\n"
            "    def test_poke(self) -> None:\n"
            "        self.sm.state.queue_pending.append('task-1')\n"
        )
        errs_call = check_no_pre_seeding(ast.parse(code_poking_call), "test.py")
        self.assertTrue(any("PRE_LINT_NO_STATE_POKING" in e for e in errs_call))

        code_clean = (
            "import unittest\n"
            "class TestTaskWorkerReal(unittest.TestCase):\n"
            "    def test_clean(self) -> None:\n"
            "        self.checked.submit('task-1', 'alpha')\n"
            "        self.checked.execute('task-1', 'alpha')\n"
        )
        errs_clean = check_no_pre_seeding(ast.parse(code_clean), "test.py")
        self.assertEqual(len(errs_clean), 0)

    def test_call_target_in_interface_rejected(self) -> None:
        code_bad = (
            "from pretense import StateMachine, transition, call_target, sut\n"
            "class StreamReaderStateMachine(StateMachine[StreamReaderState]):\n"
            "    @transition\n"
            "    def read(self) -> str:\n"
            "        target = sut(StreamReader)\n"
            "        return call_target(target.read())\n"
        )
        errs = check_no_call_target_in_interface(
            ast.parse(code_bad), "stream_reader_pretense.py", is_interface=True
        )
        self.assertTrue(any("PRE_LINT_NO_CALL_TARGET_IN_INTERFACE" in e for e in errs))

        errs_impl = check_no_call_target_in_interface(
            ast.parse(code_bad), "stream_reader_impl_pretense.py", is_interface=False
        )
        self.assertEqual(len(errs_impl), 0)

    def test_sut_method_call_in_interface_rejected(self) -> None:
        # 1. Calling sut in inner_<method> is rejected
        code_inner_sut = (
            "from pretense import StateMachine, transition, sut\n"
            "class DAGStateMachine(StateMachine[DAGState]):\n"
            "    @transition\n"
            "    def validate(self) -> None:\n"
            "        self.inner_validate()\n"
            "    def inner_validate(self) -> None:\n"
            "        target = sut(DAG)\n"
            "        target.validate()\n"
        )
        errs = check_no_call_target_in_interface(
            ast.parse(code_inner_sut), "dag_pretense.py", is_interface=True
        )
        self.assertTrue(any("Calling 'sut(...)' inside inner transition" in e for e in errs))

        # 2. Calling target method outside assert in transition is rejected
        code_target_call = (
            "from pretense import StateMachine, transition, sut\n"
            "class DAGStateMachine(StateMachine[DAGState]):\n"
            "    @transition\n"
            "    def validate(self) -> None:\n"
            "        target = sut(DAG)\n"
            "        target.validate()\n"
            "    def inner_validate(self) -> None:\n"
            "        pass\n"
        )
        errs2 = check_no_call_target_in_interface(
            ast.parse(code_target_call), "dag_pretense.py", is_interface=True
        )
        self.assertTrue(any("Calling SUT method 'validate' outside 'assert'" in e for e in errs2))

        # 3. Assert on sut(...) is accepted
        code_assert_ok = (
            "from pretense import StateMachine, transition, sut\n"
            "class DAGStateMachine(StateMachine[DAGState]):\n"
            "    @transition\n"
            "    def validate(self) -> None:\n"
            "        self.inner_validate()\n"
            "        assert sut(DAG).is_valid()\n"
            "        target = sut(DAG)\n"
            "        assert target.node_count == 1\n"
            "    def inner_validate(self) -> None:\n"
            "        pass\n"
        )
        errs3 = check_no_call_target_in_interface(
            ast.parse(code_assert_ok), "dag_pretense.py", is_interface=True
        )
        self.assertEqual(len(errs3), 0)

        # 4. Raising contract error (*Error) in inner_<method> in interface state machine is rejected
        code_inner_raise = (
            "from pretense import StateMachine, transition\n"
            "class WriterStateMachine(StateMachine[WriterState]):\n"
            "    @transition\n"
            "    def write(self, payload: str) -> None:\n"
            "        self.inner_write(payload)\n"
            "    def inner_write(self, payload: str) -> None:\n"
            "        if len(payload) == 0:\n"
            "            raise PayloadEmptyError()\n"
        )
        errs_raise = check_no_call_target_in_interface(
            ast.parse(code_inner_raise), "writer_pretense.py", is_interface=True
        )
        self.assertEqual(len(errs_raise), 1)
        self.assertIn("must never raise contract errors", errs_raise[0])

        # 5. Raising operational exception (*Exception) in inner_<method> in interface state machine is accepted
        code_inner_exc = (
            "from pretense import StateMachine, transition\n"
            "class AllocatorStateMachine(StateMachine[AllocatorState]):\n"
            "    @transition\n"
            "    def allocate(self, amount: int) -> None:\n"
            "        self.inner_allocate(amount)\n"
            "    def inner_allocate(self, amount: int) -> None:\n"
            "        if not self.state.active:\n"
            "            raise VaultInactiveException('vault inactive')\n"
        )
        errs_exc = check_no_call_target_in_interface(
            ast.parse(code_inner_exc), "allocator_pretense.py", is_interface=True
        )
        self.assertEqual(len(errs_exc), 0)

        # 6. Implementation pseudo-state machine is accepted (is_interface=False)
        errs4 = check_no_call_target_in_interface(
            ast.parse(code_inner_sut), "dag_impl_pretense.py", is_interface=False
        )
        self.assertEqual(len(errs4), 0)

    def test_interface_transition_coverage_missing_or_incomplete(self) -> None:
        code_missing_suite = (
            "from pretense import StateMachine, transition\n"
            "class VaultStateMachine(StateMachine[VaultState]):\n"
            "    @transition\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        pass\n"
        )
        errs = check_interface_transition_coverage(
            ast.parse(code_missing_suite), "vault_pretense.py", is_interface=True
        )
        self.assertTrue(
            any(
                "PRE_LINT_INTERFACE_TRANSITION_COVERAGE" in e
                and "missing a fixed test suite" in e
                for e in errs
            )
        )

        code_incomplete = (
            "import unittest\n"
            "from pretense import StateMachine, transition\n"
            "class VaultStateMachine(StateMachine[VaultState]):\n"
            "    @transition\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        pass\n"
            "    @transition\n"
            "    def withdraw(self, amount: int) -> None:\n"
            "        pass\n"
            "    @transition.seeding\n"
            "    def seed_active(self, active: bool) -> None:\n"
            "        pass\n"
            "class TestVaultFake(unittest.TestCase):\n"
            "    def test_only_deposit(self) -> None:\n"
            "        self.fake.deposit(10)\n"
        )
        errs_inc = check_interface_transition_coverage(
            ast.parse(code_incomplete), "vault_pretense.py", is_interface=True
        )
        self.assertTrue(any("transition 'withdraw'" in e for e in errs_inc))
        self.assertTrue(any("transition 'seed_active'" in e for e in errs_inc))
        self.assertTrue(
            all(
                "Advice: Ensure its required conditions can be properly reached" in e
                for e in errs_inc
            )
        )

        # When compile_hypothesis_test_case is present, fixed tests are optional
        # (only needed for branches/transitions not covered by fuzzing).
        code_with_fuzz = (
            "from pretense import StateMachine, transition, compile_hypothesis_test_case\n"
            "class VaultStateMachine(StateMachine[VaultState]):\n"
            "    @transition\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        pass\n"
            "FakeVaultFuzzTest = compile_hypothesis_test_case(proto=VaultStateMachine)\n"
        )
        errs_fuzz = check_interface_transition_coverage(
            ast.parse(code_with_fuzz), "vault_pretense.py", is_interface=True
        )
        self.assertEqual(errs_fuzz, [])

    def test_interface_transition_coverage_passing(self) -> None:
        code_complete = (
            "import unittest\n"
            "from pretense import StateMachine, transition\n"
            "class VaultStateMachine(StateMachine[VaultState]):\n"
            "    @transition\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        pass\n"
            "    @transition\n"
            "    def withdraw(self, amount: int) -> None:\n"
            "        pass\n"
            "    @transition.seeding\n"
            "    def seed_active(self, active: bool) -> None:\n"
            "        pass\n"
            "    @transition(name='pending_count')\n"
            "    def query_pending_count(self) -> int:\n"
            "        pass\n"
            "class TestVaultFake(unittest.TestCase):\n"
            "    def test_all(self) -> None:\n"
            "        self.sm.seed_active(True)\n"
            "        self.fake.deposit(10)\n"
            "        self.fake.withdraw(5)\n"
            "        _ = self.fake.pending_count\n"
            "        _ = self.fake.total\n"
        )
        errs = check_interface_transition_coverage(
            ast.parse(code_complete), "vault_pretense.py", is_interface=True
        )
        self.assertEqual(len(errs), 0)

    def test_interface_scaffold_generation(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pyi", delete=False) as f:
            f.write(
                "class KeyVault:\n"
                "    def store_key(self, key_id: str, secret: str) -> None: ...\n"
                "    def retrieve_key(self, key_id: str) -> str: ...\n"
                "    @property\n"
                "    def key_count(self) -> int: ...\n"
            )
            pyi_path = f.name
        try:
            scaffold = generate_pretense_scaffold(
                pyi_path=pyi_path,
                stem="key_vault_pretense",
                impl_stem="key_vault",
                lib_pkg="vault_pkg",
                is_interface=True,
            )
            tree = ast.parse(scaffold)
            self.assertIn("import unittest", scaffold)
            self.assertIn("class TestKeyVaultFake(unittest.TestCase):", scaffold)
            self.assertIn("def test_transitions_coverage(self) -> None:", scaffold)
            self.assertIn("self.sm.seed_initial()", scaffold)
            self.assertIn("self.fake.store_key(", scaffold)
            self.assertIn("self.fake.retrieve_key(", scaffold)
            self.assertIn("self.fake.key_count", scaffold)

            # Interface transition coverage check must pass cleanly on scaffold
            cov_errs = check_interface_transition_coverage(
                tree, "key_vault_pretense.py", is_interface=True
            )
            self.assertEqual(cov_errs, [])

            # State poking check must not flag seed_initial in StateMachine
            poke_errs = check_no_pre_seeding(tree, "key_vault_pretense.py")
            self.assertEqual(poke_errs, [])
        finally:
            os.unlink(pyi_path)

    def test_pretense_top_level_probe_rejected(self) -> None:
        source = (
            "from __future__ import annotations\n"
            "import unittest\n"
            "_PROBE_RESULT10 = 'propagated'\n"
            "try:\n"
            "    raise RuntimeError('PROBE')\n"
            "except Exception:\n"
            "    pass\n"
        )
        tree = ast.parse(source)
        errors = check_no_top_level_probes(
            "test_pretense.py", tree=tree, error_code="PRE_LINT_NO_TOP_LEVEL_PROBE"
        )
        self.assertTrue(len(errors) >= 2)
        self.assertTrue(any("PRE_LINT_NO_TOP_LEVEL_PROBE" in e for e in errors))
        self.assertTrue(
            any(
                "You are not allowed to execute the test suite or run ad-hoc probes"
                in e
                for e in errors
            )
        )

    def test_multi_module_singleton_auto_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            low_dir = os.path.join(tmp_dir, "low")
            os.makedirs(low_dir, exist_ok=True)
            tq_pyi = os.path.join(low_dir, "task_queue_impl.pyi")
            with open(tq_pyi, "w", encoding="utf-8") as f:
                f.write(
                    "from support.lib.framework import singleton_type\n\n"
                    "@singleton_type('system')\n"
                    "class TaskQueue:\n"
                    "    def submit(self, task_id: str) -> None: ...\n"
                )
            tw_pyi = os.path.join(low_dir, "task_worker_impl.pyi")
            with open(tw_pyi, "w", encoding="utf-8") as f:
                f.write(
                    "from support.lib.framework import singleton_type\n\n"
                    "@singleton_type('system')\n"
                    "class TaskWorker:\n"
                    "    def process(self, task_id: str) -> None: ...\n"
                )

            scaffold = generate_pretense_scaffold(
                pyi_path=tw_pyi,
                stem="task_worker_impl_pretense",
                impl_stem="task_worker_impl",
                lib_pkg="my_pkg",
                is_interface=False,
            )
            self.assertIn(
                "from my_pkg.task_queue_impl import __initialize__ as _tq_initialize",
                scaffold,
            )
            self.assertIn(
                "from my_pkg.task_worker_impl import __initialize__ as _tw_initialize",
                scaffold,
            )
            self.assertIn("_tq_initialize(self.registry)", scaffold)
            self.assertIn("_tw_initialize(self.registry)", scaffold)
            self.assertIn("_tq_initialize(registry)", scaffold)
            self.assertIn("_tw_initialize(registry)", scaffold)
            tree = ast.parse(scaffold)
            self.assertEqual(len(check_pretense_structure(tree)), 0)
            self.assertEqual(
                len(check_pretense_imports(scaffold, pyi_path=tw_pyi, is_impl=True)), 0
            )

    def test_try_except_in_scenario_rejected(self) -> None:
        import io
        from unittest.mock import patch
        from autofab_py.support.lib.pretense_lint import main

        code = (
            "from dataclasses import dataclass\n"
            "from typing import Any\n"
            "import unittest\n"
            "from pretense import StateMachine, transition, TransitionContext\n"
            "@dataclass\n"
            "class MyState:\n"
            "    initialized: bool = True\n"
            "class MyService:\n"
            "    def poll(self) -> None: ...\n"
            "class MyMachine(StateMachine[MyState]):\n"
            "    @transition(MyService.poll)\n"
            "    def poll(self, ctx: TransitionContext[Any, [], Any]) -> None:\n"
            "        pass\n"
            "class MyScenarioTest(unittest.TestCase):\n"
            "    def test_reject(self) -> None:\n"
            "        try:\n"
            "            pass\n"
            "        except Exception:\n"
            "            pass\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            bad_path = f.name
        try:
            stderr_capture = io.StringIO()
            with (
                patch("sys.argv", ["pretense_lint", bad_path]),
                patch("sys.stderr", stderr_capture),
            ):
                exit_code = main()
                self.assertEqual(exit_code, 1)
                output = stderr_capture.getvalue()
                self.assertIn("NO_TRY_EXCEPT_IN_TESTS", output)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_check_no_raises_in_test_cases(self) -> None:
        """Verify check_no_raises_in_test_cases catches raises() in TestCase while allowing it in SM transitions."""
        bad_code = (
            "import unittest\n"
            "from pretense import raises\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_precondition_with_raises(self) -> None:\n"
            "        with raises(ValueError):\n"
            "            self.checked.do_work()\n\n"
            "    def test_precondition_with_pretense_raises(self) -> None:\n"
            "        import pretense\n"
            "        with pretense.raises(RuntimeError):\n"
            "            self.checked.do_work()\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_no_raises_in_test_cases(bad_tree, "test_file.py")
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("PRE_LINT_NO_RAISES_IN_TEST_CASE" in e for e in errs))
        self.assertTrue(all("strictly prohibited" in e for e in errs))

        # self.checked.violating is allowed
        good_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_precondition_violating(self) -> None:\n"
            "        self.checked.violating(ValueError).do_work()\n"
            "    def test_operational_exception_assert_raises(self) -> None:\n"
            "        with self.assertRaises(NetworkException):\n"
            "            self.checked.do_work()\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_no_raises_in_test_cases(good_tree, "good_file.py")
        self.assertEqual(len(good_errs), 0)

        # with raises(...) in StateMachine transitions is allowed
        sm_code = (
            "from pretense import StateMachine, transition, raises, call_target\n\n"
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    @transition(Target.method)\n"
            "    def method(self) -> None:\n"
            "        with raises(OperationalException):\n"
            "            ret = call_target(target.method())\n"
        )
        sm_tree = ast.parse(sm_code)
        sm_errs = check_no_raises_in_test_cases(sm_tree, "sm_file.py")
        self.assertEqual(len(sm_errs), 0)

    def test_check_no_raises_for_errors(self) -> None:
        """Verify check_no_raises_for_errors rejects raises(*Error) while permitting raises(*Exception)."""
        bad_code = (
            "from pretense import StateMachine, transition, raises\n\n"
            "class MyStateMachine(StateMachine):\n"
            "    @transition(Target.method1)\n"
            "    def method1(self) -> None:\n"
            "        with raises(NodeNotFoundError):\n"
            "            self.inner_method1()\n"
            "    @transition(Target.method2)\n"
            "    def method2(self) -> None:\n"
            "        with raises((KeyError, CycleError)):\n"
            "            self.inner_method2()\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_no_raises_for_errors(bad_tree, "bad_sm.py")
        self.assertEqual(len(errs), 3)
        self.assertTrue(all("PRE_LINT_NO_RAISES_ERROR" in e for e in errs))
        self.assertTrue(all("require_arg" in e and "require(" in e for e in errs))
        self.assertTrue(all("DO NOT rename or redefine" in e for e in errs))

        exc_code = (
            "from pretense import StateMachine, transition, raises\n\n"
            "class MyStateMachine(StateMachine):\n"
            "    @transition(Target.method1)\n"
            "    def method1(self) -> None:\n"
            "        with raises(VaultInactiveException):\n"
            "            self.inner_method1()\n"
        )
        exc_tree = ast.parse(exc_code)
        exc_errs = check_no_raises_for_errors(exc_tree, "exc_sm.py")
        self.assertEqual(len(exc_errs), 1)
        self.assertTrue(any("PRE_LINT_NO_RAISES" in e for e in exc_errs))

    def test_no_assert_raises(self) -> None:
        """Verifies check_no_assert_raises rejects assertRaises and assertRaisesRegex (PN_NO_ASSERT_RAISES)."""
        bad_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_precondition_assert_raises(self) -> None:\n"
            "        self.assertRaises(ValueError, self.checked.do_work)\n"
            "    def test_precondition_with_assert_raises(self) -> None:\n"
            "        with self.assertRaises(ValueError):\n"
            "            self.checked.do_work()\n"
            "    def test_regex(self) -> None:\n"
            "        with self.assertRaisesRegex(ValueError, 'msg'):\n"
            "            self.checked.do_work()\n"
            "    def test_exception_assert_raises(self) -> None:\n"
            "        with self.assertRaises(NetworkException):\n"
            "            self.checked.do_work()\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_no_assert_raises(bad_tree, "test_file.py")
        self.assertEqual(len(errs), 4)
        self.assertTrue(all("PN_NO_ASSERT_RAISES" in e for e in errs))

        good_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_precondition_violating(self) -> None:\n"
            "        self.checked.violating(ValueError).do_work()\n"
            "    def test_operational_exception_violating(self) -> None:\n"
            "        self.checked.violating(NetworkException).do_work()\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_no_assert_raises(good_tree, "good_file.py")
        self.assertEqual(len(good_errs), 0)

    def test_when_raised_asserts_only(self) -> None:
        """Verifies check_when_raised_blocks allows only assert statements inside whenRaised."""
        from support.lib.pretense_lint import check_when_raised_blocks

        good_code = (
            "class SM:\n"
            "    def op(self) -> None:\n"
            "        with whenRaised(NetworkException):\n"
            "            assert self.inner_count() == 0\n"
        )
        self.assertEqual(check_when_raised_blocks(ast.parse(good_code), "good.py"), [])

        bad_code = (
            "class SM:\n"
            "    def op(self) -> None:\n"
            "        with whenRaised(NetworkException):\n"
            "            x = self.inner_count()\n"
            "            assert x == 0\n"
        )
        errs = check_when_raised_blocks(ast.parse(bad_code), "bad.py")
        self.assertEqual(len(errs), 1)
        self.assertIn("PN_WHEN_RAISED_ASSERTS_ONLY", errs[0])

    def test_no_isinstance(self) -> None:
        """Verifies check_no_isinstance rejects isinstance() calls (PN_NO_ISINSTANCE)."""
        from support.lib.pretense_lint import check_no_isinstance

        bad_code = "def f(x: str) -> None:\n    assert isinstance(x, str)\n"
        errs = check_no_isinstance(ast.parse(bad_code), "bad.py")
        self.assertEqual(len(errs), 1)
        self.assertIn("PN_NO_ISINSTANCE", errs[0])

        good_code = "def f(x: str) -> None:\n    assert len(x) >= 0\n"
        self.assertEqual(check_no_isinstance(ast.parse(good_code), "good.py"), [])

    def test_sequence_literal_equality_rejected(self) -> None:
        """Verifies check_sequence_literal_equality flags unnormalized tuple/list literal comparisons (PN_SEQUENCE_EQ)."""
        from support.lib.pretense_lint import check_sequence_literal_equality

        bad_code = (
            "class T:\n"
            "    def test_x(self) -> None:\n"
            "        self.assertEqual(self.checked.open_order_ids(), ('o1',))\n"
            "        assert self.sut.open_order_ids() == ['o1']\n"
        )
        good_code = (
            "class T:\n"
            "    def test_x(self) -> None:\n"
            "        self.assertEqual(tuple(self.checked.open_order_ids()), ('o1',))\n"
            "        assert list(self.sut.open_order_ids()) == ['o1']\n"
        )
        errs = check_sequence_literal_equality(ast.parse(bad_code), "bad.py")
        self.assertEqual(len(errs), 2)
        self.assertIn("PN_SEQUENCE_EQ", errs[0])
        self.assertEqual(check_sequence_literal_equality(ast.parse(good_code), "good.py"), [])

    def test_single_param_repeated_in_or_not_composite(self) -> None:
        """Verifies repeated mentions of one parameter (e.g. a in s1 or a in s2) are not treated as composite."""
        from support.lib.pretense_lint import check_require_arg_domain_form

        code = (
            "class SM:\n"
            "    @transition(Target.op)\n"
            "    def op(self, order_id: str) -> None:\n"
            "        require_arg(order_id in self.inner_a() or order_id in self.inner_b(), error=NotFoundError)\n"
            "        require_arg(order_id not in self.inner_b(), error=StateError)\n"
        )
        self.assertEqual(check_require_arg_domain_form(ast.parse(code), "sm.py"), [])

    def test_no_direct_real_access(self) -> None:
        """Verifies check_no_direct_real_access rejects self.real in test methods (PN_NO_DIRECT_REAL_ACCESS)."""
        bad_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.real = MyTarget()\n"
            "        self.checked = self.sm.as_checked(MyTarget, self.real)\n"
            "    def test_direct_real_call(self) -> None:\n"
            "        self.real.configure(0)\n"
            "    def test_direct_real_attr(self) -> None:\n"
            "        assert self.real.capacity == 100\n"
        )
        bad_tree = ast.parse(bad_code)
        errs = check_no_direct_real_access(bad_tree, "test_file.py")
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("PN_NO_DIRECT_REAL_ACCESS" in e for e in errs))

        good_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.real = MyTarget()\n"
            "        self.checked = self.sm.as_checked(MyTarget, self.real)\n"
            "    def test_via_checked(self) -> None:\n"
            "        self.checked.configure(10)\n"
            "        assert self.checked.capacity == 10\n"
            "        self.checked.violating(ValueError).configure(0)\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_no_direct_real_access(good_tree, "good_file.py")
        self.assertEqual(len(good_errs), 0)

    def test_terminal_violating(self) -> None:
        """Verifies check_terminal_violating enforces violating(...) as strictly terminal (PN_TERMINAL_VIOLATING)."""
        # Bad: violating is followed by another statement
        bad_not_last = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_violating_not_last(self) -> None:\n"
            "        self.checked.violating(ValueError).configure(0)\n"
            "        self.checked.validate()\n"
        )
        tree = ast.parse(bad_not_last)
        errs = check_terminal_violating(tree, "test_file.py")
        self.assertEqual(len(errs), 1)
        self.assertIn("PN_TERMINAL_VIOLATING", errs[0])
        self.assertIn("must be the final statement", errs[0])

        # Bad: multiple violating statements in the same test method
        bad_multiple = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_multiple_violations(self) -> None:\n"
            "        self.checked.violating(ValueError).configure(0)\n"
            "        self.checked.violating(TypeError).configure('bad')\n"
        )
        tree = ast.parse(bad_multiple)
        errs = check_terminal_violating(tree, "test_file.py")
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("PN_TERMINAL_VIOLATING" in e for e in errs))

        # Bad: with violating as context manager is strictly prohibited (PN_NO_WITH_VIOLATING)
        bad_with = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_with_violating(self) -> None:\n"
            "        with self.checked.violating(ValueError):\n"
            "            self.checked.configure(0)\n"
        )
        tree = ast.parse(bad_with)
        errs = check_terminal_violating(tree, "test_file.py")
        self.assertEqual(len(errs), 1)
        self.assertIn("PN_NO_WITH_VIOLATING", errs[0])

        # Good: violating as single terminal direct call
        good_call = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_valid_violating(self) -> None:\n"
            "        self.checked.configure(10)\n"
            "        self.checked.violating(ValueError).configure(0)\n"
        )
        tree = ast.parse(good_call)
        errs = check_terminal_violating(tree, "test_file.py")
        self.assertEqual(len(errs), 0)

        # Good: normal test without violating
        good_normal = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def test_normal(self) -> None:\n"
            "        self.checked.configure(10)\n"
            "        assert self.checked.capacity == 10\n"
        )
        tree = ast.parse(good_normal)
        errs = check_terminal_violating(tree, "test_file.py")
        self.assertEqual(len(errs), 0)

    def test_no_direct_sm_access_in_real_tests(self) -> None:
        """Verifies check_no_direct_sm_access_in_real_tests rejects self.sm in Test*Real methods (PN_NO_DIRECT_SM_ACCESS_IN_REAL_TEST)."""
        bad_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.sm = TargetStateMachine()\n"
            "        self.checked = self.sm.as_checked(Target, self.real)\n"
            "    def test_bad_push(self) -> None:\n"
            "        self.sm.push(1)\n"
            "    def test_bad_size(self) -> None:\n"
            "        sz = self.sm.prop_size()\n"
        )
        tree = ast.parse(bad_code)
        errs = check_no_direct_sm_access_in_real_tests(tree, "test_impl_pretense.py")
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("PN_NO_DIRECT_SM_ACCESS_IN_REAL_TEST" in e for e in errs))

        good_code = (
            "import unittest\n\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.sm = TargetStateMachine()\n"
            "        self.checked = self.sm.as_checked(Target, self.real)\n"
            "    def test_good_push(self) -> None:\n"
            "        self.checked.push(1)\n"
            "        assert self.checked.size == 1\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_no_direct_sm_access_in_real_tests(good_tree, "test_impl_pretense.py")
        self.assertEqual(len(good_errs), 0)

        # In Test*Fake, self.sm is allowed for seeding
        fake_code = (
            "import unittest\n\n"
            "class TestTargetFake(unittest.TestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.sm = TargetStateMachine()\n"
            "    def test_fake_seeding(self) -> None:\n"
            "        self.sm.seed_initial()\n"
        )
        fake_tree = ast.parse(fake_code)
        fake_errs = check_no_direct_sm_access_in_real_tests(fake_tree, "test_pretense.py")
        self.assertEqual(len(fake_errs), 0)

    def test_impl_allowed_classes_only(self) -> None:
        """Verifies check_impl_allowed_classes_only rejects unauthorized auxiliary classes in impl modules (PN_IMPL_ALLOWED_CLASSES_ONLY)."""
        bad_code = (
            "import unittest\n"
            "from typing import Protocol\n"
            "class _CheckedAdapter(Protocol):\n"
            "    pass\n"
            "class _CheckedTarget:\n"
            "    pass\n"
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    pass\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    pass\n"
        )
        tree = ast.parse(bad_code)
        errs = check_impl_allowed_classes_only(tree, "target_impl_pretense.py", is_impl=True)
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("PN_IMPL_ALLOWED_CLASSES_ONLY" in e for e in errs))
        self.assertIn("_CheckedAdapter", errs[0])
        self.assertIn("_CheckedTarget", errs[1])

        # Ignored when is_impl is False
        iface_errs = check_impl_allowed_classes_only(tree, "target_pretense.py", is_impl=False)
        self.assertEqual(len(iface_errs), 0)

        good_code = (
            "import unittest\n"
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    pass\n"
            "class TestTargetImplReal(unittest.TestCase):\n"
            "    pass\n"
        )
        good_tree = ast.parse(good_code)
        good_errs = check_impl_allowed_classes_only(good_tree, "target_impl_pretense.py", is_impl=True)
        self.assertEqual(len(good_errs), 0)

    def test_lifecycle_test_case_recognized_in_impl_pretense(self) -> None:
        """Verifies check_pretense_structure recognizes LifecycleTestCase as a valid test case base."""
        code = (
            "from support.lib.lifecycle import LifecycleTestCase\n"
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    pass\n"
            "class TestTargetImplReal(LifecycleTestCase):\n"
            "    def test_scenario(self) -> None:\n"
            "        pass\n"
        )
        tree = ast.parse(code)
        errs = check_pretense_structure(tree, "target_impl_pretense.py", is_interface=False)
        self.assertFalse(
            any("PRE_LINT_MISSING_TEST_CASES" in e for e in errs),
            f"LifecycleTestCase should satisfy test case requirement, got: {errs}",
        )
        self.assertFalse(
            any("PRE_LINT_MISSING_STATE_OR_SM" in e for e in errs),
            f"Module should be recognized as initialized, got: {errs}",
        )

    def test_check_no_assert_or_state_mutation_in_interface_inner(self) -> None:
        """Verifies check_no_call_target_in_interface rejects assert and self.state mutations in interface inner transitions."""
        code_assert = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    def inner_step(self, x: int) -> int:\n"
            "        assert x > 0\n"
            "        return x\n"
        )
        tree_assert = ast.parse(code_assert)
        errs_assert = check_no_call_target_in_interface(tree_assert, "target_pretense.py", is_interface=True)
        self.assertTrue(any("PRE_LINT_NO_ASSERT_IN_INNER" in e for e in errs_assert))

        code_state = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    def inner_step(self, x: int) -> int:\n"
            "        self.state.count = x\n"
            "        return x\n"
        )
        tree_state = ast.parse(code_state)
        errs_state = check_no_call_target_in_interface(tree_state, "target_pretense.py", is_interface=True)
        self.assertTrue(any("PRE_LINT_NO_STATE_MUTATION_IN_INNER" in e for e in errs_state))

        good_code = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    def inner_step(self, x: int) -> int:\n"
            "        return x + self.state.count\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_no_call_target_in_interface(tree_good, "target_pretense.py", is_interface=True)
        self.assertEqual(len(errs_good), 0)

    def test_check_no_super_in_impl_inner(self) -> None:
        """Verifies check_no_super_in_impl_inner rejects super() calls in implementation inner transitions."""
        bad_code = (
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    def inner_step(self, x: int) -> int:\n"
            "        return super().inner_step(x)\n"
        )
        tree_bad = ast.parse(bad_code)
        errs_bad = check_no_super_in_impl_inner(tree_bad, "target_impl_pretense.py", is_impl=True)
        self.assertTrue(any("PRE_LINT_NO_SUPER_IN_IMPL_INNER" in e for e in errs_bad))

        # Ignored when is_impl is False
        errs_iface = check_no_super_in_impl_inner(tree_bad, "target_pretense.py", is_impl=False)
        self.assertEqual(len(errs_iface), 0)

        good_code = (
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    def inner_step(self, x: int) -> int:\n"
            "        target: TargetClass = sut(TargetClass)\n"
            "        return target.step(x)\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_no_super_in_impl_inner(tree_good, "target_impl_pretense.py", is_impl=True)
        self.assertEqual(len(errs_good), 0)

    def test_check_no_domain_any(self) -> None:
        """Verifies check_no_domain_any rejects Domain.any() and Domain.any across pretense state machines."""
        bad_call = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.foo)\n"
            "    def foo(self, x: Any) -> None:\n"
            "        require_arg(x, Domain.any())\n"
        )
        tree_call = ast.parse(bad_call)
        errs_call = check_no_domain_any(tree_call, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_DOMAIN_ANY" in e for e in errs_call))

        bad_attr = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.foo)\n"
            "    def foo(self, x: Any) -> None:\n"
            "        require_arg(x, Domain.any)\n"
        )
        tree_attr = ast.parse(bad_attr)
        errs_attr = check_no_domain_any(tree_attr, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_DOMAIN_ANY" in e for e in errs_attr))

        good_code = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.foo)\n"
            "    def foo(self, x: str) -> None:\n"
            "        require_arg(x, Domain.type(str))\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_no_domain_any(tree_good, "target_pretense.py")
        self.assertEqual(len(errs_good), 0)

    def test_check_require_sticks_to_error(self) -> None:
        """Verifies require and require_arg reject operational exceptions (*Exception) and enforce contract errors (*Error)."""
        bad_require_kw = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require(self.state.is_ready, error=NetworkException)\n"
        )
        tree = ast.parse(bad_require_kw)
        errs = check_require_sticks_to_error(tree, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_MUST_BE_ERROR" in e and "NetworkException" in e for e in errs))

        bad_require_pos = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require(self.state.is_ready, NetworkException)\n"
        )
        tree_pos = ast.parse(bad_require_pos)
        errs_pos = check_require_sticks_to_error(tree_pos, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_MUST_BE_ERROR" in e and "NetworkException" in e for e in errs_pos))

        bad_require_arg = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self, x: int) -> None:\n"
            "        require_arg(x, Domain.integers(), error=TimeoutException)\n"
        )
        tree_arg = ast.parse(bad_require_arg)
        errs_arg = check_require_sticks_to_error(tree_arg, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_MUST_BE_ERROR" in e and "TimeoutException" in e for e in errs_arg))

        good_code = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self, x: int) -> None:\n"
            "        require(self.state.is_ready, error=InvalidStateError)\n"
            "        require_arg(x, Domain.integers(), error=OutOfRangeError)\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_require_sticks_to_error(tree_good, "target_pretense.py")
        self.assertEqual(len(errs_good), 0)

    def test_check_require_env_sticks_to_exception(self) -> None:
        """Verifies require_env rejects contract violation errors (*Error) and requires operational exceptions (*Exception)."""
        bad_code_error = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require_env(self.state.is_ready, InvalidStateError, 'failed')\n"
        )
        tree = ast.parse(bad_code_error)
        errs = check_require_env_sticks_to_exception(tree, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_ENV_MUST_BE_EXCEPTION" in e and "InvalidStateError" in e for e in errs))

        bad_code_non_exception = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require_env(self.state.is_ready, SomeFault, 'failed')\n"
        )
        tree_ne = ast.parse(bad_code_non_exception)
        errs_ne = check_require_env_sticks_to_exception(tree_ne, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_ENV_MUST_BE_EXCEPTION" in e and "SomeFault" in e for e in errs_ne))

        good_code = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require_env(self.state.is_ready, NetworkException, 'failed')\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_require_env_sticks_to_exception(tree_good, "target_pretense.py")
        self.assertEqual(len(errs_good), 0)

    def test_check_violating_sticks_to_error(self) -> None:
        """Verifies .violating(...) accepts both *Error and *Exception while rejecting bare Exception."""
        bad_code = (
            "class TestImplReal(LifecycleTestCase):\n"
            "    def test_bare(self) -> None:\n"
            "        self.checked.violating(Exception).allocate(10)\n"
        )
        errs = check_violating_sticks_to_error(ast.parse(bad_code), "target_impl_pretense.py")
        self.assertTrue(any("PRE_LINT_VIOLATING_MUST_BE_ERROR" in e for e in errs))

        good_code = (
            "class TestImplReal(LifecycleTestCase):\n"
            "    def test_limit(self) -> None:\n"
            "        self.checked.violating(AllocationLimitError).allocate(10)\n"
            "    def test_inactive(self) -> None:\n"
            "        self.checked.violating(VaultInactiveException).allocate(10)\n"
        )
        errs_good = check_violating_sticks_to_error(ast.parse(good_code), "target_impl_pretense.py")
        self.assertEqual(len(errs_good), 0)

    def test_check_impl_env_state_bindings(self) -> None:
        """Verifies impl pseudo-SMs bind every Env[...] field from implemented interfaces."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            unit = root / "parts" / "alloc"
            (unit / "high").mkdir(parents=True)
            (unit / "pretense").mkdir(parents=True)
            (unit / "high" / "alloc_impl.md").write_text("implements: alloc\n", encoding="utf-8")
            (unit / "pretense" / "alloc_pretense.py").write_text(
                "from dataclasses import dataclass\n"
                "from pretense import Env\n"
                "@dataclass\n"
                "class AllocatorState:\n"
                "    allocated: int = 0\n"
                "    vault_active: Env[bool] = True\n",
                encoding="utf-8",
            )
            (unit / "pretense" / "vault_pretense.py").write_text(
                "from dataclasses import dataclass\n"
                "from pretense import Env\n"
                "@dataclass\n"
                "class VaultState:\n"
                "    is_active: Env[bool] = True\n",
                encoding="utf-8",
            )
            impl_path = unit / "pretense" / "alloc_impl_pretense.py"

            bad_impl = (
                "from vault_pretense import make_vault_fake\n"
                "class AllocatorImplPseudoStateMachine(AllocatorStateMachine):\n"
                "    def __init__(self) -> None:\n"
                "        super().__init__()\n"
            )
            errs = check_impl_env_state_bindings(ast.parse(bad_impl), str(impl_path))
            self.assertTrue(any("PRE_LINT_UNBOUND_ENV_STATE" in e and "vault_active" in e for e in errs))
            self.assertFalse(any("is_active" in e for e in errs))

            good_impl = (
                "from vault_pretense import make_vault_fake\n"
                "class AllocatorImplPseudoStateMachine(AllocatorStateMachine):\n"
                "    def __init__(self) -> None:\n"
                "        super().__init__()\n"
                "        self.bind('vault_active', lambda: self.sut_state(VaultState).is_active)\n"
            )
            errs_good = check_impl_env_state_bindings(ast.parse(good_impl), str(impl_path))
            self.assertEqual(len(errs_good), 0)

    def test_check_no_raise_in_state_machine(self) -> None:
        """Verifies explicit raise statements are rejected in StateMachine and PseudoStateMachine classes."""
        bad_code_raise_transition = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        if not self.state.is_ready:\n"
            "            raise NetworkException('failed')\n"
        )
        tree = ast.parse(bad_code_raise_transition)
        errs = check_no_raise_in_state_machine(tree, "target_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_RAISE" in e for e in errs))

        bad_code_raise_inner = (
            "class TargetImplPseudoStateMachine(TargetStateMachine):\n"
            "    def inner_step(self) -> None:\n"
            "        raise RuntimeError('failed')\n"
        )
        tree_inner = ast.parse(bad_code_raise_inner)
        errs_inner = check_no_raise_in_state_machine(tree_inner, "target_impl_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_RAISE" in e for e in errs_inner))

        good_code = (
            "class TargetStateMachine(StateMachine[TargetState]):\n"
            "    @transition(TargetClass.step)\n"
            "    def step(self) -> None:\n"
            "        require_env(self.state.is_ready, NetworkException, 'failed')\n"
            "        self.inner_step()\n"
            "    def inner_step(self) -> None:\n"
            "        return None\n"
            "class TestScenario(unittest.TestCase):\n"
            "    def test_something(self) -> None:\n"
            "        with self.assertRaises(NetworkException):\n"
            "            pass\n"
        )
        tree_good = ast.parse(good_code)
        errs_good = check_no_raise_in_state_machine(tree_good, "target_pretense.py")
        self.assertEqual(len(errs_good), 0)

    def test_resolve_lib_pkg_prefers_pyproject_over_inner_autofab_toml(self) -> None:
        """Verifies scoped package resolution anchors at pyproject.toml rather than parts/autofab.toml."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = os.path.join(tmpdir, "ws")
            pkg_dir = os.path.join(root, "run_scope", "parts", "ring_buffer")
            lib_dir = os.path.join(pkg_dir, "lib")
            pretense_dir = os.path.join(pkg_dir, "pretense")
            os.makedirs(lib_dir)
            os.makedirs(pretense_dir)

            with open(os.path.join(root, "pyproject.toml"), "w", encoding="utf-8") as f:
                f.write("[project]\nname = 'test'\n")
            with open(
                os.path.join(root, "run_scope", "parts", "autofab.toml"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write("methodology = '//autofab_py'\n")

            lib_mod = os.path.join(lib_dir, "ring_buffer.py")
            with open(lib_mod, "w", encoding="utf-8") as f:
                f.write("class RingBuffer: pass\n")

            pretense_mod = os.path.join(pretense_dir, "ring_buffer_pretense.py")
            with open(pretense_mod, "w", encoding="utf-8") as f:
                f.write(
                    "from run_scope.parts.ring_buffer.lib.ring_buffer import RingBuffer\n"
                )

            resolved_dir, resolved_pkg = _resolve_lib_dir_and_pkg(
                pretense_mod, "run_scope/parts/ring_buffer/lib"
            )
            self.assertEqual(os.path.realpath(resolved_dir), os.path.realpath(lib_dir))
            self.assertEqual(resolved_pkg, "run_scope.parts.ring_buffer.lib")

            import_errs = check_test_imports(resolved_pkg, pretense_mod)
            self.assertEqual(import_errs, [])

    def test_is_uninitialized_recognizes_qualified_state_machine_base(self) -> None:
        """Verifies module-qualified *StateMachine base classes count as initialized."""
        code = (
            "from run_scope.parts.ring_buffer.pretense import ring_buffer_pretense\n"
            "from support.lib.lifecycle import LifecycleTestCase\n"
            "class RingBufferImplPseudoStateMachine(ring_buffer_pretense.RingBufferStateMachine):\n"
            "    pass\n"
            "class TestRingBufferImplReal(LifecycleTestCase):\n"
            "    def test_ok(self) -> None:\n"
            "        pass\n"
        )
        self.assertFalse(is_uninitialized_pretense_module(code))

    def test_no_local_exception_class(self) -> None:
        bad = ast.parse("class BufferEmptyError(Exception):\n    pass\n")
        errs = check_no_local_exception_class(bad, "ring_buffer_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_LOCAL_EXCEPTION_CLASS" in e for e in errs))

        good = ast.parse("class RingBufferState:\n    pass\n")
        self.assertEqual(check_no_local_exception_class(good, "ring_buffer_pretense.py"), [])

    def test_no_module_level_sut(self) -> None:
        bad_class = ast.parse(
            "class RingBufferPseudoSM:\n"
            "    target = sut(RingBuffer)\n"
        )
        errs = check_no_module_level_sut(bad_class, "ring_buffer_impl_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_MODULE_LEVEL_SUT" in e for e in errs))

        good_method = ast.parse(
            "class RingBufferPseudoSM:\n"
            "    def inner_pop(self) -> int:\n"
            "        target = sut(RingBuffer)\n"
            "        return target.pop()\n"
        )
        self.assertEqual(check_no_module_level_sut(good_method, "ring_buffer_impl_pretense.py"), [])

    def test_no_violating_in_interface(self) -> None:
        bad = ast.parse("checked.violating(BufferEmptyError).pop()\n")
        errs = check_no_violating_in_interface(bad, "ring_buffer_pretense.py", is_interface=True)
        self.assertTrue(any("PRE_LINT_NO_VIOLATING_IN_INTERFACE" in e for e in errs))
        self.assertEqual(
            check_no_violating_in_interface(bad, "ring_buffer_impl_pretense.py", is_interface=False),
            [],
        )

    def test_unbound_initial_state_factory(self) -> None:
        bad = ast.parse(
            "class SolverStateMachine:\n"
            "    pass\n"
            "Fuzz = compile_hypothesis_test_case(\n"
            "    proto=proto,\n"
            "    initial_state_factory=SolverStateMachine.make_initial_state,\n"
            ")\n"
        )
        errs = check_unbound_initial_state_factory(bad, "solver_impl_pretense.py")
        self.assertTrue(any("PRE_LINT_UNBOUND_INITIAL_STATE_FACTORY" in e for e in errs))

        good = ast.parse(
            "class SolverStateMachine:\n"
            "    pass\n"
            "proto = SolverStateMachine()\n"
            "Fuzz = compile_hypothesis_test_case(\n"
            "    proto=proto,\n"
            "    initial_state_factory=proto.make_initial_state,\n"
            ")\n"
        )
        self.assertEqual(
            check_unbound_initial_state_factory(good, "solver_impl_pretense.py"),
            [],
        )

    def test_setup_super_order(self) -> None:
        bad = ast.parse(
            "class TestSolverReal(LifecycleTestCase):\n"
            "    def setUp(self) -> None:\n"
            "        self.engine = get_singleton(RangeEngine)\n"
            "        super().setUp()\n"
        )
        errs = check_setup_super_order(bad, "solver_impl_pretense.py")
        self.assertTrue(any("PRE_LINT_SETUP_SUPER_ORDER" in e for e in errs))

        good = ast.parse(
            "class TestSolverReal(LifecycleTestCase):\n"
            "    def setUp(self) -> None:\n"
            "        super().setUp()\n"
            "        self.engine = get_singleton(RangeEngine)\n"
        )
        self.assertEqual(check_setup_super_order(good, "solver_impl_pretense.py"), [])


    def test_check_no_domain(self) -> None:
        bad_import = ast.parse("from pretense import StateMachine, Domain, transition\n")
        errs = check_no_domain(bad_import, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_ARG_NO_DOMAIN" in e for e in errs))

        bad_call = ast.parse("require_arg(x, Domain.range(1, 10))\n")
        errs2 = check_no_domain(bad_call, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_REQUIRE_ARG_NO_DOMAIN" in e for e in errs2))

        good = ast.parse("require_arg(x, int)\nrequire_arg(y, lambda v: v > 0)\n")
        self.assertEqual(check_no_domain(good, "test_pretense.py"), [])

    def test_check_domain_call_purity(self) -> None:
        bad = ast.parse(
            "@domain()\n"
            "def is_valid_tok(val: str) -> bool:\n"
            "    return helper_svc.validate(val)\n"
        )
        errs = check_domain_call_purity(bad, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_UNPROXIED_RECEIVER" in e for e in errs))

        good = ast.parse(
            "@domain()\n"
            "def is_valid_tok(val: str) -> bool:\n"
            "    return bool(re.fullmatch(r'[a-z]+', val)) and val.islower()\n"
        )
        self.assertEqual(check_domain_call_purity(good, "test_pretense.py"), [])

        good_compiled_regex = ast.parse(
            "@domain()\n"
            "def is_valid_id(val: str) -> bool:\n"
            "    return bool(_VALID_ID_RE.fullmatch(val))\n"
        )
        self.assertEqual(
            check_domain_call_purity(good_compiled_regex, "test_pretense.py"), []
        )

    def test_check_no_state_fixture_pool(self) -> None:
        bad = ast.parse("require_arg(priority, self.state.priority_options)\n")
        errs = check_no_state_fixture_pool(bad, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_STATE_FIXTURE_POOL" in e for e in errs))

        good = ast.parse("require_arg(node_id, self.state.node_ids)\n")
        self.assertEqual(check_no_state_fixture_pool(good, "test_pretense.py"), [])

        # Static fixture pool disguised with a non-_pool name (only seeded, never mutated by @transition)
        disguised = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition.seeding\n"
            "    def seed(self):\n"
            "        self.state.range_texts.extend(['>=1.0.0', '^1.0.0', '~1.0.0', '1.x'])\n"
            "    @transition(Engine.parse_range)\n"
            "    def parse_range(self, text: str):\n"
            "        require_arg(text, self.state.range_texts)\n"
        )
        disguised_errs = check_no_state_fixture_pool(disguised, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_STATE_FIXTURE_POOL" in e for e in disguised_errs))

        # Literal-only dummy mutation in @transition must still be rejected
        fake_mutated = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Engine.parse_range)\n"
            "    def parse_range(self, text: str):\n"
            "        require_arg(text, self.state.range_texts)\n"
            "        self.state.range_texts.append('1.0.0')\n"
        )
        fake_mut_errs = check_no_state_fixture_pool(fake_mutated, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_STATE_FIXTURE_POOL" in e for e in fake_mut_errs))

        # Genuine state collection mutated dynamically by a @transition must pass
        dynamic_state = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Repo.register)\n"
            "    def register(self, name: str):\n"
            "        require_arg(name, str)\n"
            "        self.state.registered_names.append(name)\n"
            "    @transition(Repo.get)\n"
            "    def get(self, name: str):\n"
            "        require_arg(name, self.state.registered_names)\n"
        )
        self.assertEqual(check_no_state_fixture_pool(dynamic_state, "test_pretense.py"), [])

    def test_check_no_inner_call_in_assert(self) -> None:
        tautology = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Engine.satisfies)\n"
            "    def satisfies(self, v, r, inc):\n"
            "        ret = self.inner_satisfies(v, r, inc)\n"
            "        assert ret == self.inner_satisfies(v, r, inc)\n"
            "        return ret\n"
        )
        errs = check_no_inner_call_in_assert(tautology, "test_pretense.py")
        self.assertTrue(any("PRE_LINT_NO_INNER_CALL_IN_ASSERT" in e for e in errs))

        antisymmetry = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Engine.compare_precedence)\n"
            "    def compare_precedence(self, v1, v2):\n"
            "        ret = self.inner_compare_precedence(v1, v2)\n"
            "        assert (ret > 0) == (self.inner_compare_precedence(v2, v1) < 0)\n"
            "        return ret\n"
        )
        self.assertEqual(check_no_inner_call_in_assert(antisymmetry, "test_pretense.py"), [])

    def test_check_require_arg_domain_form(self) -> None:
        from autofab_py.support.lib.pretense_lint import check_require_arg_domain_form

        bad = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Target.op)\n"
            "    def op(self, a: int, b: int) -> None:\n"
            "        require_arg(b > 0)\n"
            "        require_arg(a > 0)\n"
            "        require_arg(a <= b)\n"
            "        require_arg(b < 100)\n"
            "        require(self.inner_ok())\n"
        )
        errs = check_require_arg_domain_form(bad, "test_pretense.py")
        self.assertTrue(any("PN_ORDER_PARAM_SEQUENCE" in e for e in errs))
        self.assertTrue(any("PN_ORDER_SINGLE_BEFORE_COMPOSITE" in e for e in errs))
        self.assertTrue(any("PN_ORDER_REQUIRE_BEFORE_REQUIRE_ARG" in e for e in errs))

        good = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Target.op)\n"
            "    def op(self, a: int, b: int) -> None:\n"
            "        require(self.inner_ok())\n"
            "        valid(a, lambda: (1, 2))\n"
            "        require_arg(a > 0)\n"
            "        require_arg(b > 0)\n"
            "        require_arg(a <= b)\n"
        )
        self.assertEqual(check_require_arg_domain_form(good, "test_pretense.py"), [])

        contract_order = ast.parse(
            "class SM(StateMachine):\n"
            "    @transition(Target.op)\n"
            "    def op(self, a: int, b: int) -> None:\n"
            "        require_arg(b > 0, error=BadBError)\n"
            "        require_arg(a > 0, error=BadAError)\n"
        )
        self.assertEqual(check_require_arg_domain_form(contract_order, "test_pretense.py"), [])

    def test_check_no_tautology(self) -> None:
        from autofab_py.support.lib.pretense_lint import check_no_tautology

        bad = ast.parse(
            "def f(x):\n"
            "    assert True\n"
            "    assert x > 0 or True\n"
            "    assert x == x\n"
            "    assert x >= x\n"
            "    assert x == 1\n"
        )
        errs = check_no_tautology(bad, "test_pretense.py")
        self.assertEqual(len(errs), 4)
        self.assertTrue(all("PN_NO_TAUTOLOGY" in e for e in errs))

    def test_check_no_unbound_impl_inner(self) -> None:
        from autofab_py.support.lib.pretense_lint import check_no_unbound_impl_inner

        with tempfile.TemporaryDirectory() as tmpdir:
            iface_p = os.path.join(tmpdir, "foo_pretense.py")
            impl_p = os.path.join(tmpdir, "foo_impl_pretense.py")
            with open(iface_p, "w", encoding="utf-8") as f:
                f.write(
                    "class FooStateMachine:\n"
                    "    def inner_op_a(self): ...\n"
                    "    def inner_op_b(self): ...\n"
                )
            bad_tree = ast.parse(
                "class FooImplStateMachine(FooStateMachine):\n"
                "    def inner_op_a(self): return 1\n"
            )
            errs = check_no_unbound_impl_inner(bad_tree, impl_p, is_impl=True)
            self.assertEqual(len(errs), 1)
            self.assertIn("PRE_LINT_UNBOUND_IMPL_INNER", errs[0])
            self.assertIn("inner_op_b", errs[0])

            bound_tree = ast.parse(
                "@bind_sut(Foo)\n"
                "class FooImplStateMachine(FooStateMachine):\n"
                "    pass\n"
            )
            self.assertEqual(check_no_unbound_impl_inner(bound_tree, impl_p, is_impl=True), [])

    def test_check_stateless_intf_and_stateful_fake_split(self) -> None:
        bad_split = ast.parse(
            "class VaultStateMachine(StateMachine[None]):\n"
            "    @transition(Vault.deposit)\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        require(self.state.active)\n"
            "        self.inner_deposit(amount)\n"
            "    def inner_deposit(self, amount: int) -> None:\n"
            "        raise NotImplementedError\n"
            "class VaultFakeStateMachine(VaultStateMachine):\n"
            "    @transition(Vault.withdraw)\n"
            "    def withdraw(self, amount: int) -> None:\n"
            "        require_arg(amount, int)\n"
            "    def inner_deposit(self, amount: int) -> None:\n"
            "        self.state.balance += amount\n"
        )
        errs = check_no_call_target_in_interface(
            bad_split, "pretense/vault_pretense.py", is_interface=True
        )
        self.assertTrue(any("PRE_LINT_INTF_NO_STATE" in e for e in errs))
        self.assertTrue(any("PRE_LINT_FAKE_NO_OUTER_TRANSITION" in e for e in errs))
        self.assertTrue(any("PRE_LINT_FAKE_NO_REQUIRE" in e for e in errs))
        self.assertFalse(any("PRE_LINT_NO_STATE_MUTATION_IN_INNER" in e for e in errs))

        good_split = ast.parse(
            "class VaultStateMachine(StateMachine[None]):\n"
            "    @transition(Vault.deposit)\n"
            "    def deposit(self, amount: int) -> None:\n"
            "        self.inner_deposit(amount)\n"
            "    def inner_deposit(self, amount: int) -> None:\n"
            "        raise NotImplementedError\n"
            "class VaultFakeStateMachine(VaultStateMachine):\n"
            "    @transition.seeding\n"
            "    def seed_balance(self, bal: int) -> None:\n"
            "        self.state.balance = bal\n"
            "    def inner_deposit(self, amount: int) -> None:\n"
            "        self.state.balance = self.state.balance + amount\n"
        )
        self.assertEqual(
            check_no_call_target_in_interface(
                good_split, "pretense/vault_pretense.py", is_interface=True
            ),
            [],
        )

    def test_reject_legacy_pretense_intf_and_pretense_impl_dirs(self) -> None:
        tree = ast.parse("class FooStateMachine(StateMachine[None]): pass\n")
        intf_errs = check_pretense_structure(
            tree, "parts/pkg/pretense_intf/foo_pretense.py", is_interface=True
        )
        impl_errs = check_pretense_structure(
            tree, "parts/pkg/pretense_impl/foo_impl_pretense.py", is_interface=False
        )
        self.assertTrue(
            any("no longer supported" in e for e in intf_errs),
            f"Expected rejection for pretense_intf/: {intf_errs}",
        )
        self.assertTrue(
            any("no longer supported" in e for e in impl_errs),
            f"Expected rejection for pretense_impl/: {impl_errs}",
        )

    def test_stage1_slug_coverage_gate_and_no_slug_references_exemption(self) -> None:
        from autofab_py.support.lib import slug_lint

        with tempfile.TemporaryDirectory() as tmp_dir:
            low_dir = os.path.join(tmp_dir, "low")
            pretense_dir = os.path.join(tmp_dir, "pretense")
            lib_dir = os.path.join(tmp_dir, "lib")
            os.makedirs(low_dir, exist_ok=True)
            os.makedirs(pretense_dir, exist_ok=True)
            os.makedirs(lib_dir, exist_ok=True)
            pyi_path = os.path.join(low_dir, "ring.pyi")
            with open(pyi_path, "w", encoding="utf-8") as f:
                f.write(
                    "class Ring:\n"
                    "    def push(self, x: int) -> None:\n"
                    '        """\n'
                    "        - [slug:ring.push.non_neg]: x >= 0\n"
                    "        - [slug:ring.push.stored]: item stored\n"
                    '        """\n'
                    "        ...\n"
                )
            p_file = os.path.join(pretense_dir, "ring_pretense.py")
            good_src = (
                "def push(self, x: int) -> None:\n"
                "    require_arg(x, int)  # [slug:ring.push.non_neg]\n"
                "    assert True  # [slug:ring.push.stored]\n"
            )
            self.assertEqual(
                slug_lint.check_no_slug_references(good_src, p_file), []
            )
            self.assertEqual(
                slug_lint.check_pretense_slug_coverage(
                    good_src, ast.parse(good_src), p_file, pyi_path
                ),
                [],
            )

            missing_src = "def push(self, x: int) -> None:\n    require_arg(x, int)  # [slug:ring.push.non_neg]\n"
            miss_errs = slug_lint.check_pretense_slug_coverage(
                missing_src, ast.parse(missing_src), p_file, pyi_path
            )
            self.assertTrue(any("PRE_LINT_MISSING_SLUG" in e for e in miss_errs))

            unknown_src = good_src + "    assert True  # [slug:ring.push.bogus]\n"
            unk_errs = slug_lint.check_pretense_slug_coverage(
                unknown_src, ast.parse(unknown_src), p_file, pyi_path
            )
            self.assertTrue(any("PRE_LINT_UNKNOWN_SLUG" in e for e in unk_errs))

            bad_place_src = good_src + "    y = 1  # [slug:ring.push.stored]\n"
            place_errs = slug_lint.check_pretense_slug_coverage(
                bad_place_src, ast.parse(bad_place_src), p_file, pyi_path
            )
            self.assertTrue(any("PRE_LINT_SLUG_PLACEMENT" in e for e in place_errs))

            lib_file = os.path.join(lib_dir, "ring.py")
            lib_errs = slug_lint.check_no_slug_references(
                "# ring.push.stored\n", lib_file
            )
            self.assertTrue(len(lib_errs) > 0)

    def test_interface_scaffold_preplaces_slugs_and_initial_seeding(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pyi", delete=False) as f:
            f.write(
                "class Vault:\n"
                "    def put(self, k: str) -> None:\n"
                '        """Store key.\n\n'
                "        PRECONDITIONS:\n"
                "        - [slug:vault.put.nonempty_key]: MUST be non-empty.\n\n"
                "        POSTCONDITIONS:\n"
                "        - [slug:vault.put.stored]: MUST store key.\n"
                '        """\n'
                "        ...\n"
            )
            pyi_path = f.name
        try:
            scaffold = generate_pretense_scaffold(
                pyi_path=pyi_path,
                stem="vault_pretense",
                impl_stem="vault",
                lib_pkg="vault_pkg",
                is_interface=True,
            )
            self.assertIn("# [slug:vault.put.nonempty_key]", scaffold)
            self.assertIn("# [slug:vault.put.stored]", scaffold)
            self.assertIn("@transition.initial_seeding()", scaffold)
            ast.parse(scaffold)
        finally:
            os.unlink(pyi_path)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""role_check_files_smoke_test.py — Smoke tests for per-role workspace provisioning and bin/check_files.

Verifies that every role declared in autofab_roles.toml can be commissioned into
a fresh role workspace for a valid, passing project and execute bin/check_files
with exit code 0 without invoking any AI/LLM.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from typing import Any

import pytest

_repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
for _p in [
    _repo_root,
    os.path.join(_repo_root, "autofab_py"),
    os.path.join(_repo_root, "autofab"),
    os.path.join(_repo_root, "autofab/support/lib"),
    os.path.join(_repo_root, "autofab_py/support/lib"),
]:
    if _p not in sys.path and os.path.isdir(_p):
        sys.path.insert(0, _p)

from autofab.parts.workspace.lib import provision_impl, roles_impl


def _write_file(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


class RoleCheckFilesSmokeTest(unittest.TestCase):
    """Smoke tests ensuring bin/check_files passes in freshly provisioned workspaces for all roles."""

    phase_cm: Any = None

    def setUp(self) -> None:
        from autofab.parts.agent.lib import session as agent_session
        from autofab.parts.control.lib import control_asm
        from autofab.parts.core.lib import file_paths_impl
        from autofab.parts.metadata.lib import metadata_asm
        from autofab.parts.workspace.lib import workspace_asm
        from autofab.parts.workspace_cli.lib import workspace_cli_asm
        from support.lib.lifecycle import enter_phase

        file_paths_impl.__initialize__()
        workspace_asm.__initialize__()
        control_asm.__initialize__()
        metadata_asm.__initialize__()
        workspace_cli_asm.__initialize__()
        self.phase_cm = enter_phase(agent_session.agent_session)
        self.phase_cm.__enter__()

        self._orig_bwd = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
        self._orig_exp = os.environ.get("AUTOFAB_EXPERIMENT")
        os.environ.pop("AUTOFAB_EXPERIMENT", None)

        self.test_dir = os.path.realpath(tempfile.mkdtemp())
        self.fake_repo = os.path.join(self.test_dir, "fake_repo")
        os.makedirs(self.fake_repo, exist_ok=True)
        os.environ["BUILD_WORKSPACE_DIRECTORY"] = _repo_root

        self._build_fixture_repo()

    def tearDown(self) -> None:
        if self._orig_bwd is not None:
            os.environ["BUILD_WORKSPACE_DIRECTORY"] = self._orig_bwd
        else:
            os.environ.pop("BUILD_WORKSPACE_DIRECTORY", None)
        if self._orig_exp is not None:
            os.environ["AUTOFAB_EXPERIMENT"] = self._orig_exp
        if self.phase_cm is not None:
            self.phase_cm.__exit__(None, None, None)
        shutil.rmtree(self.test_dir, ignore_errors=True)
        ws_parent = os.path.join(
            os.path.dirname(self.fake_repo),
            f"{os.path.basename(self.fake_repo)}_role_workspaces",
        )
        shutil.rmtree(ws_parent, ignore_errors=True)

    def _build_fixture_repo(self) -> None:
        # Root configs
        _write_file(
            os.path.join(self.fake_repo, "autofab.toml"),
            'methodology = "//autofab_py"\n',
        )
        _write_file(
            os.path.join(self.fake_repo, "pyright_spec.json"),
            json.dumps(
                {
                    "reportMissingImports": "none",
                    "pythonVersion": "3.12",
                    "typeCheckingMode": "standard",
                },
                indent=2,
            )
            + "\n",
        )
        _write_file(
            os.path.join(self.fake_repo, "pyrightconfig.json"),
            json.dumps(
                {
                    "extraPaths": [
                        ".",
                        "autofab_py",
                        "autofab_py/support/lib",
                        "myproj/parts/core/lib",
                        "myproj/parts/core/low",
                        "myproj/parts/core/pretense",
                    ],
                    "pythonVersion": "3.12",
                    "typeCheckingMode": "standard",
                    "reportMissingImports": "error",
                },
                indent=2,
            )
            + "\n",
        )

        # Copy autofab_py methodology directory into fake_repo so commission
        # resolves autofab_roles.toml, guides, and support linters cleanly.
        shutil.copytree(
            os.path.join(_repo_root, "autofab_py"),
            os.path.join(self.fake_repo, "autofab_py"),
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        # Symlink autofab so package_runner_zipapps bundles cli_tool_impl into ws/bin/*
        os.symlink(
            os.path.join(_repo_root, "autofab"),
            os.path.join(self.fake_repo, "autofab"),
        )

        # Scope config with combined pipeline so all roles are active
        _write_file(
            os.path.join(self.fake_repo, "myproj", "parts", "autofab.toml"),
            'methodology = "//autofab_py"\npipeline = "combined"\n',
        )

        part_dir = os.path.join(self.fake_repo, "myproj", "parts", "core")
        _write_file(os.path.join(self.fake_repo, "myproj", "__init__.py"), "")
        _write_file(os.path.join(self.fake_repo, "myproj", "parts", "__init__.py"), "")
        _write_file(os.path.join(part_dir, "__init__.py"), "")
        _write_file(os.path.join(part_dir, "lib", "__init__.py"), "")
        _write_file(os.path.join(part_dir, "tests", "__init__.py"), "")
        _write_file(os.path.join(part_dir, "pretense", "__init__.py"), "")

        # 1. High-level specifications
        _write_file(
            os.path.join(part_dir, "high", "counter.md"),
            """# counter interface component

## Purpose

The counter interface component defines the contract for an integer counter.

A shared counter contract decouples callers from concrete storage mechanisms.

**Out of scope:** Persistence and serialization; these are handled by other components.

## Types and Behavior

A *counter* tracks a non-negative integer *value* starting at zero.

Incrementing a counter by a positive *delta* adds *delta* to *value* and returns the new *value*. Incrementing by a non-positive *delta* fails with an error.
""",
        )
        _write_file(
            os.path.join(part_dir, "high", "counter_impl.md"),
            """# counter_impl implementation component

implements: counter

## Purpose

The counter_impl implementation component realizes an in-memory integer counter.

Providing a concrete in-memory implementation satisfies the counter interface without external state.

**Out of scope:** Persistence and serialization; these are handled by other components.

## Types and Behavior

An *in-memory counter* implements the *counter* interface using a mutable integer field initialized to zero.

Incrementing by a positive *delta* updates the stored field and returns the updated *value*. Incrementing by a non-positive *delta* raises an error without modifying the stored *value*.
""",
        )

        # 2. Planning specifications
        _write_file(
            os.path.join(part_dir, "planning", "counter.md"),
            """# counter interface component

## Intent

The counter interface decouples integer counting from concrete storage.

## Factored Contracts

### Typing

- `Counter` is a system-scoped singleton protocol exposing `value` and `increment(delta: int) -> int`.

### Contracts

- Incrementing by a non-positive delta raises `InvalidDeltaError`. [counter_increment_positive_delta]
- Incrementing by a positive delta adds delta to value and returns the updated value. [counter_increment_adds_delta]

### Woven Contracts

- Valid increments update the observable `value` property monotonically. [counter_increment_adds_delta]

## Grounding

### Knowledge Provisions

- Integer counter protocol for system-tier services. [counter_protocol]

### Knowledge Requirements

- Callers must enter the system lifecycle phase before resolving `Counter`.
  - Grounded: [counter_protocol]
""",
        )
        _write_file(
            os.path.join(part_dir, "planning", "counter_impl.md"),
            """# counter_impl implementation component

## Intent

The counter_impl component provides an in-memory `Counter` singleton.

## Factored Contracts

### Typing

- `InMemoryCounter` implements `Counter` with an integer field initialized to zero.

### Contracts

- `InMemoryCounter` enforces positive deltas and updates internal state. [counter_impl_enforces_delta]

### Woven Contracts

- State remains unchanged when `InvalidDeltaError` is raised. [counter_impl_enforces_delta]

## Grounding

### Knowledge Provisions

- In-memory implementation of `Counter`. [counter_impl_in_memory]

### Knowledge Requirements

- Callers must enter the system lifecycle phase before resolving `Counter`.
  - Grounded: [counter_impl_in_memory]
""",
        )

        # 3. Scenarios
        _write_file(
            os.path.join(part_dir, "scenarios", "counter.md"),
            """# counter scenarios

## Scenario 1: Increment positive delta
- Given a fresh counter with value 0
- When increment(3) is called
- Then it returns 3 and value is 3.

## Scenario 2: Reject non-positive delta
- Given a counter
- When increment(0) is called
- Then InvalidDeltaError is raised.
""",
        )
        _write_file(
            os.path.join(part_dir, "scenarios", "counter_impl.md"),
            """# counter_impl scenarios

## Scenario 1: InMemoryCounter increments
- Given InMemoryCounter()
- When increment(2) is called
- Then value becomes 2.
""",
        )

        # 4. Low-level specifications
        _write_file(
            os.path.join(part_dir, "low", "counter.pyi"),
            '''"""Low-level interface specification for counter."""

from __future__ import annotations

from typing import Protocol
from support.lib.framework import operation, singleton_type
from support.lib.lifecycle import Singleton, SystemTier


@singleton_type("system")
class Counter(Singleton[SystemTier], Protocol):
    """Integer counter singleton protocol."""

    @property
    def value(self) -> int:
        """Current counter value."""
        ...

    @operation
    def increment(self, delta: int) -> int:
        """Increments counter by delta and returns the new value.

        POSTCONDITIONS:
        - [slug:counter.increment.adds_delta]: MUST add delta to value and return updated value.
        """
        ...
''',
        )
        _write_file(
            os.path.join(part_dir, "low", "counter_impl.pyi"),
            '''"""Low-level implementation specification for counter_impl."""

from __future__ import annotations

from support.lib.framework import operation, singleton_type
from . import counter


@singleton_type("system")
class InMemoryCounter(counter.Counter):
    """In-memory counter singleton implementation."""

    @property
    def value(self) -> int:
        """Current counter value."""
        ...

    @operation
    def increment(self, delta: int) -> int:
        """Increments counter by delta and returns the new value."""
        ...
''',
        )

        # 5. Library code
        _write_file(
            os.path.join(part_dir, "lib", "counter.py"),
            '''"""Counter interface definitions."""

from __future__ import annotations

from typing import Protocol
from support.lib.lifecycle import Singleton, SystemTier


class Counter(Singleton[SystemTier], Protocol):
    """Integer counter singleton protocol."""

    @property
    def value(self) -> int:
        """Current counter value."""
        ...

    def increment(self, delta: int) -> int:
        """Increments counter by delta and returns the new value."""
        ...
''',
        )
        _write_file(
            os.path.join(part_dir, "lib", "counter_impl.py"),
            '''"""In-memory counter implementation."""

from __future__ import annotations

from support.lib.lifecycle import system
from . import counter


class InMemoryCounter(counter.Counter):
    """In-memory counter singleton implementation."""

    tier = system

    def __init__(self) -> None:
        self._value = 0

    @property
    def value(self) -> int:
        return self._value

    def increment(self, delta: int) -> int:
        self._value += delta
        return self._value
''',
        )

        # 6. Unit tests (100% coverage of counter_impl.py)
        _write_file(
            os.path.join(part_dir, "tests", "counter_impl_test.py"),
            '''"""Unit tests for counter_impl."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase, enter_phase, system
from myproj.parts.core.lib import counter_impl


class TestInMemoryCounter(LifecycleTestCase):
    """Tests for InMemoryCounter."""

    def test_increment(self) -> None:
        with enter_phase(system):
            c = counter_impl.InMemoryCounter()
            self.assertEqual(c.value, 0)
            self.assertEqual(c.increment(3), 3)
            self.assertEqual(c.value, 3)


if __name__ == "__main__":
    unittest.main()
''',
        )

        # 7. Pretense interface and implementation verification modules
        _write_file(
            os.path.join(part_dir, "pretense", "counter_pretense.py"),
            '''"""Pretense interface specification for counter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
import unittest

from pretense import (
    StateMachine,
    require_arg,
    synthesize_fake,
    transition,
)
from pretense.compiler import compile_hypothesis_test_case

import myproj.parts.core.lib.counter as counter


@dataclass
class CounterState:
    """Canonical model state for Counter."""

    value: int = 0


class CounterStateMachine(StateMachine[Any]):
    """Stateless interface state machine for Counter."""

    @transition(name="value")
    def value(self) -> int:
        ret = self.inner_value()
        assert isinstance(ret, int)
        return ret

    def inner_value(self) -> int:
        ...

    @transition(counter.Counter.increment)
    def increment(self, delta: int) -> int:
        require_arg(delta, int)
        ret = self.inner_increment(delta)
        # [slug:counter.increment.adds_delta]
        assert isinstance(ret, int)
        return ret

    def inner_increment(self, delta: int) -> int:
        ...


class CounterFakeStateMachine(CounterStateMachine):
    """Fake implementation state machine for Counter."""

    def make_initial_state(self) -> CounterState:
        return CounterState()

    def inner_value(self) -> int:
        return self.state.value

    def inner_increment(self, delta: int) -> int:
        self.state.value += delta
        return self.state.value


FakeCounter = synthesize_fake(CounterFakeStateMachine)


def make_counter_fake(state: Optional[CounterState] = None) -> counter.Counter:
    """Synthesizes fake instance for Counter."""
    return FakeCounter(state=state or CounterState())


class FakeCounterFuzzTest(unittest.TestCase):
    """Property fuzz test for CounterFakeStateMachine."""

    def test_fuzz(self) -> None:
        compile_hypothesis_test_case(CounterFakeStateMachine)()


class TestCounterFake(unittest.TestCase):
    """Direct tests exercising synthesized Counter fake."""

    def test_fake_counter(self) -> None:
        fake = make_counter_fake()
        assert fake.value == 0
        assert fake.increment(2) == 2
        assert fake.value == 2
''',
        )
        _write_file(
            os.path.join(part_dir, "pretense", "counter_impl_pretense.py"),
            '''"""Pretense implementation verification for counter_impl."""

from __future__ import annotations

import unittest

from pretense import call_target, sut
from pretense.compiler import compile_hypothesis_test_case

import myproj.parts.core.lib.counter_impl as counter_impl
from myproj.parts.core.pretense.counter_pretense import CounterStateMachine


class CounterImplStateMachine(CounterStateMachine):
    """Implementation state machine binding CounterStateMachine to InMemoryCounter."""

    def inner_value(self) -> int:
        target = sut(counter_impl.InMemoryCounter)
        return call_target(target.value)

    def inner_increment(self, delta: int) -> int:
        target = sut(counter_impl.InMemoryCounter)
        return call_target(target.increment(delta))


class TestInMemoryCounterReal(unittest.TestCase):
    """Fixed scenario and property fuzz tests for InMemoryCounter."""

    def test_fuzz(self) -> None:
        compile_hypothesis_test_case(CounterImplStateMachine)()

    def test_increment_direct(self) -> None:
        c = counter_impl.InMemoryCounter()
        assert c.value == 0
        assert c.increment(2) == 2
''',
        )

    @pytest.mark.timeout(300)
    def test_all_roles_check_files_pass_in_fresh_workspace(self) -> None:
        """Commission every role dynamically and verify bin/check_files passes on owned targets."""
        resolver = roles_impl.RoleResolver()
        provisioner = provision_impl.WorkspaceProvisioner()

        role_defs = list(
            resolver.list_roles(repo_root=self.fake_repo, dir_scope="myproj")
        )
        self.assertGreater(len(role_defs), 0)

        units = [
            ("counter", "interface"),
            ("counter_impl", "implementation"),
        ]
        unit_dir = "myproj/parts/core"

        for r_def in role_defs:
            ws_desc = provisioner.commission(
                r_def.role_name,
                "myproj",
                repo_root=self.fake_repo,
                reset=True,
            )
            ws_dir = ws_desc.workspace_dir
            check_bin = os.path.join(ws_dir, "bin", "check_files")
            get_work_bin = os.path.join(ws_dir, "bin", "get_work")
            self.assertTrue(
                os.path.isfile(check_bin),
                f"Missing bin/check_files in workspace for role {r_def.role_name}",
            )

            env = dict(os.environ)
            env["BUILD_WORKSPACE_DIRECTORY"] = ws_dir
            env["UV_PROJECT"] = _repo_root
            py_bin_dir = os.path.dirname(sys.executable)
            env["PATH"] = f"{py_bin_dir}:{env.get('PATH', '')}"
            existing_pp = env.get("PYTHONPATH", "")
            if _repo_root not in existing_pp.split(os.pathsep):
                env["PYTHONPATH"] = (
                    f"{_repo_root}{os.pathsep}{existing_pp}"
                    if existing_pp
                    else _repo_root
                )

            # Sanity-check bin/get_work runs cleanly without AI
            gw_res = subprocess.run(
                [get_work_bin],
                cwd=ws_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(
                gw_res.returncode,
                0,
                f"bin/get_work failed for role '{r_def.role_name}':\n"
                f"STDOUT:\n{gw_res.stdout}\nSTDERR:\n{gw_res.stderr}",
            )

            active_types = set(r_def.active_component_types or [])
            checked_any = False
            for unit_name, ctype in units:
                if active_types and ctype not in active_types:
                    continue

                if r_def.src_pattern:
                    target = r_def.src_pattern.format(
                        unit_dir=unit_dir, unit_name=unit_name
                    )
                else:
                    # Auditor roles have no src_pattern; target the primary unit file
                    lib_cand = f"{unit_dir}/lib/{unit_name}.py"
                    low_cand = f"{unit_dir}/low/{unit_name}.pyi"
                    target = (
                        lib_cand
                        if os.path.isfile(os.path.join(ws_dir, lib_cand))
                        else low_cand
                    )

                checked_any = True
                with self.subTest(role=r_def.role_name, unit=unit_name, target=target):
                    res = subprocess.run(
                        [check_bin, target],
                        cwd=ws_dir,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                    self.assertEqual(
                        res.returncode,
                        0,
                        f"bin/check_files failed for role '{r_def.role_name}' "
                        f"on '{target}' (exit {res.returncode}):\n"
                        f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
                    )

            self.assertTrue(
                checked_any,
                f"No targets checked for role '{r_def.role_name}'",
            )


if __name__ == "__main__":
    unittest.main()

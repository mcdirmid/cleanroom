"""Unit tests for pretense_impl conforming strictly to public contracts."""

import unittest
from dataclasses import dataclass, field
from typing import Any, List, Optional
from pathlib import Path

import hypothesis.strategies as st
from hypothesis.stateful import run_state_machine_as_test
from support.lib.lifecycle import LifecycleRegistry, enter_phase, get_singleton, system
from pretense.parts.pretense.lib import pretense
from pretense.parts.pretense.lib import pretense_impl
from pretense.parts.pretense.lib.pretense_impl import (
    ActiveStepTracker,
    PretenseEngine,
    WatchdogMonitor,
    compile_hypothesis_test_case,
    main,
    run_pretense_cli,
)


class DummyCounter:
    def __init__(self) -> None:
        self.count: int = 0

    def increment(self, step: int = 1) -> int:
        self.count += step
        return self.count

    def reset(self) -> None:
        self.count = 0


class PretenseImplTest(unittest.TestCase):
    def setUp(self) -> None:
        pretense_impl.__initialize__()

    def test_sentinels_and_outcomes(self) -> None:
        """Verify sentinel behavior, equality, and unwrapping."""
        nb = pretense.NotBound
        self.assertFalse(bool(nb))
        self.assertEqual(repr(nb), "NotBound")

        val = pretense.Value(42)
        self.assertEqual(val.unwrap(), 42)
        self.assertEqual(val, pretense.Value(42))
        self.assertNotEqual(val, pretense.Value(43))

        exc = ValueError("boom")
        raised = pretense.Raised(exc)
        self.assertEqual(raised.message, "boom")
        with self.assertRaises(ValueError):
            raised.unwrap()

    def test_require_and_require_arg_error_modes(self) -> None:
        """Verify require and require_arg error parameter behavior and contract violation exceptions."""

        class CustomContractError(Exception):
            pass

        # 1. Passing condition succeeds
        pretense.require(True, error=CustomContractError)
        pretense.require_arg(
            5, pretense.Domain.integers(min_value=0), error=CustomContractError
        )
        pretense.require_arg(
            5, pretense.Domain.integers(min_value=0), CustomContractError
        )

        # 2. Failing condition throws specified Error
        with self.assertRaises(CustomContractError):
            pretense.require(False, error=CustomContractError)
        with self.assertRaises(CustomContractError):
            pretense.require_arg(
                -1, pretense.Domain.integers(min_value=0), error=CustomContractError
            )
        with self.assertRaises(CustomContractError):
            pretense.require_arg(
                -1, pretense.Domain.integers(min_value=0), CustomContractError
            )

        # 3. Failing condition without specified error throws PretenseSpecificationError
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require(False)
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg(-1, pretense.Domain.integers(min_value=0))

    def test_transition_and_state_machine(self) -> None:
        """Verify transition registration, execution, and invariant checking."""
        t_inc = pretense.Transition("increment")
        t_inc.require(lambda state, this: state["count"] >= 0)
        t_inc.arguments(lambda state, this, *args: (1,) if not args else args)
        t_inc.returns(
            lambda state, this, *args, outcome=pretense.NotBound: pretense.Value(
                state["count"] + args[0]
            )
        )
        t_inc.provide(
            lambda state, this, *args, result=None: state.__setitem__(
                "count", state["count"] + args[0]
            )
        )

        state = {"count": 0}
        inv_called = [False]

        def check_positive(st: Any, sm: Any) -> None:
            self.assertGreaterEqual(st["count"], 0)
            inv_called[0] = True

        sm = pretense.StateMachine(
            state=state,
            transitions=[t_inc],
            invariants=[check_positive],
        )

        res = sm.dispatch_transition("increment", 5)
        self.assertEqual(res, 5)
        self.assertEqual(state["count"], 5)
        self.assertTrue(inv_called[0])

    def test_fake_adapter_dispatch(self) -> None:
        """Verify fake adapter dispatches method calls to matching transitions."""
        t_inc = pretense.Transition("increment")
        t_inc.arguments(lambda state, this, *args, **kwargs: (args[0] if args else 1,))
        t_inc.returns(
            lambda state, this, *args, outcome=pretense.NotBound: pretense.Value(
                state["count"] + args[0]
            )
        )
        t_inc.provide(
            lambda state, this, *args, result=None: state.__setitem__(
                "count", state["count"] + args[0]
            )
        )

        class CounterProto:
            def increment(self, step: int = 1) -> int: ...

        state = {"count": 10}
        sm = pretense.StateMachine(state=state, transitions=[t_inc])
        fake = sm.as_fake(CounterProto)

        result = fake.increment(2)
        self.assertEqual(result, 12)
        self.assertEqual(state["count"], 12)

    def test_class_based_state_machine_with_transition_context(self) -> None:
        """Verify class-based StateMachine with @transition methods and TransitionContext."""
        from dataclasses import dataclass, field
        from hypothesis.stateful import run_state_machine_as_test

        @dataclass
        class CounterState:
            count: int = 0
            history: list[int] = field(default_factory=list)

        class RealCounter:
            def __init__(self) -> None:
                self.val: int = 0

            def increment(self, step: int = 1) -> int:
                self.val += step
                return self.val

            def reset(self) -> None:
                self.val = 0

        class CounterStateMachine(pretense.StateMachine[CounterState]):
            def __init__(
                self,
                state: Optional[CounterState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or CounterState(), singletons=singletons)

            @pretense.transition(RealCounter.increment)
            def step_inc(
                self, ctx: pretense.TransitionContext[RealCounter, [int], int]
            ) -> None:
                ctx.antecedent(lambda: self.state.count < 100)
                ctx.arguments(
                    step=pretense.Domain(
                        strategy=lambda: 1, validator=lambda step=1: step > 0
                    ),
                )
                ctx.returns(lambda step=1: self.state.count + step)
                ctx.consequent(
                    lambda res, step=1: (
                        setattr(self.state, "count", self.state.count + step),
                        self.state.history.append(step),
                    )
                )

            @pretense.transition(RealCounter.reset)
            def step_reset(
                self, ctx: pretense.TransitionContext[RealCounter, [], None]
            ) -> None:
                ctx.antecedent(lambda: self.state.count > 0)
                ctx.arguments()
                ctx.returns(lambda: None)
                ctx.consequent(lambda: setattr(self.state, "count", 0))

            def invariant_non_negative(self) -> None:
                assert self.state.count >= 0, "count must not be negative"

        # 1. Verify Fake Adapter behavior
        sm = CounterStateMachine()
        fake = sm.as_fake(RealCounter)
        res = fake.increment(5)
        self.assertEqual(res, 5)
        self.assertEqual(sm.state.count, 5)
        self.assertEqual(sm.state.history, [5])

        fake.reset()
        self.assertEqual(sm.state.count, 0)

        # 2. Verify Hypothesis test case generation and execution
        real = RealCounter()
        test_sm = CounterStateMachine(singletons={RealCounter: real})
        test_case_cls = test_sm.to_hypothesis_test_case()
        run_state_machine_as_test(test_case_cls)

    def test_transition_context_raises(self) -> None:
        """Verify error specification with ctx.raises."""

        class Divider:
            def divide(self, a: int, b: int) -> int:
                if b == 0:
                    raise ZeroDivisionError("division by zero")
                return a // b

        class DividerStateMachine(pretense.StateMachine[dict[str, Any]]):
            def __init__(
                self, singletons: Optional[dict[type[Any], Any]] = None
            ) -> None:
                super().__init__(state={}, singletons=singletons)

            @pretense.transition(Divider.divide)
            def divide_by_zero(
                self, ctx: pretense.TransitionContext[Divider, [int, int], int]
            ) -> None:
                ctx.arguments(
                    a=pretense.Domain(strategy=lambda: 10, validator=lambda a: True),
                    b=pretense.Domain(strategy=lambda: 0, validator=lambda b: b == 0),
                )
                ctx.raises(ZeroDivisionError, match="division by zero")

        # Fake raises ZeroDivisionError
        sm = DividerStateMachine()
        fake = sm.as_fake(Divider)
        with self.assertRaises(ZeroDivisionError):
            fake.divide(10, 0)

    def test_active_step_tracker(self) -> None:
        """Verify active step tracking and diagnostic formatting."""
        # When no step is active, diagnostic is empty string
        diag = ActiveStepTracker.format_active_step_diagnostic()
        self.assertEqual(diag, "")
        self.assertIsNone(ActiveStepTracker.get_active_step())

    def test_watchdog_arm_and_disarm(self) -> None:
        """Verify watchdog monitor handles arming and clean disarming."""
        # Arming with 0 or negative timeout is a no-op
        handle_zero = WatchdogMonitor.arm(0.0)
        self.assertIsNone(handle_zero)
        WatchdogMonitor.disarm(handle_zero)

        # Arming with positive timeout returns a handle that can be disarmed
        handle = WatchdogMonitor.arm(10.0, target_name="test_target")
        self.assertIsNotNone(handle)
        WatchdogMonitor.disarm(handle)

    def test_watchdog_resolve_suite_deadline(self) -> None:
        """Verify suite deadline clamps inside parent verification timeout bounds."""
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(WatchdogMonitor.resolve_suite_deadline(100.0))

        with mock.patch.dict(os.environ, {"AUTOFAB_VERIFY_TIMEOUT": "120.0"}):
            self.assertEqual(WatchdogMonitor.resolve_suite_deadline(100.0), 205.0)

        with mock.patch.dict(os.environ, {"CLEANROOM_VERIFY_TIMEOUT": "20.0"}):
            self.assertEqual(WatchdogMonitor.resolve_suite_deadline(100.0), 110.0)

    def test_transition_context_mutual_exclusivity(self) -> None:
        """Verify that declaring both ctx.raises and ctx.returns raises ValueError."""
        ctx1 = pretense.TransitionContext(name="step_a")
        ctx1.returns(lambda: 42)
        with self.assertRaises(ValueError) as cm:
            ctx1.raises(ValueError)
        self.assertIn(
            "cannot declare both ctx.raises(...) and ctx.returns(...)",
            str(cm.exception),
        )

        ctx2 = pretense.TransitionContext(name="step_b")
        ctx2.raises(ValueError)
        with self.assertRaises(ValueError) as cm:
            ctx2.returns(lambda: 42)
        self.assertIn(
            "cannot declare both ctx.raises(...) and ctx.returns(...)",
            str(cm.exception),
        )

    def test_safe_instantiate_multi_argument_exception(self) -> None:
        """Verify that fake adapter safely instantiates multi-argument dataclass exceptions."""
        from dataclasses import dataclass

        @dataclass
        class MultiArgError(Exception):
            message: str
            package_name: str
            code: int = 404

        class PkgRepo:
            def find_pkg(self, name: str) -> str:
                return name

        class PkgRepoStateMachine(pretense.StateMachine[dict[str, Any]]):
            def __init__(
                self, singletons: Optional[dict[type[Any], Any]] = None
            ) -> None:
                super().__init__(state={}, singletons=singletons)

            @pretense.transition(PkgRepo.find_pkg)
            def missing_pkg(
                self, ctx: pretense.TransitionContext[PkgRepo, [str], str]
            ) -> None:
                ctx.arguments(
                    name=pretense.Domain(
                        strategy=lambda: "ghost", validator=lambda name: name == "ghost"
                    )
                )
                ctx.raises(MultiArgError, match="ghost not found")

        sm = PkgRepoStateMachine()
        fake = sm.as_fake(PkgRepo)
        with self.assertRaises(MultiArgError) as cm:
            fake.find_pkg("ghost")
        self.assertIn("ghost not found", str(cm.exception))
        self.assertEqual(cm.exception.package_name, "<mock_package_name>")

    def test_return_contract_violation_diagnostic_reason(self) -> None:
        """Verify that diagnostic reason is included when SUT produces value on ctx.raises transition."""

        class EchoService:
            def echo(self, text: str) -> str:
                return text

        class EchoStateMachine(pretense.StateMachine[dict[str, Any]]):
            def __init__(
                self, singletons: Optional[dict[type[Any], Any]] = None
            ) -> None:
                super().__init__(state={}, singletons=singletons)

            @pretense.transition(EchoService.echo)
            def echo_step(
                self, ctx: pretense.TransitionContext[EchoService, [str], str]
            ) -> None:
                ctx.arguments(
                    text=pretense.Domain(
                        strategy=lambda: "hello", validator=lambda text: True
                    )
                )
                ctx.raises(ValueError, match="fail")

        real = EchoService()
        test_sm = EchoStateMachine(singletons={EchoService: real})
        test_case_cls = test_sm.to_hypothesis_test_case()
        with self.assertRaises(AssertionError) as cm:
            run_state_machine_as_test(test_case_cls)
        err_msg = str(cm.exception)
        self.assertIn("Return Contract Violation", err_msg)
        self.assertIn("was declared with ctx.raises(ValueError)", err_msg)
        self.assertIn(
            "produced a return value Value('hello') instead of raising", err_msg
        )

    def test_transition_context_type_checking_with_pyright(self) -> None:
        """Verify that Pyright catches attribute typos and type errors on TransitionContext lambdas."""
        import subprocess
        import tempfile

        invalid_code = """
from pretense import TransitionContext

class Version:
    major: int
    is_prerelease: bool

class VersionRange:
    text: str

class SUT:
    def check(self, v: Version, r: VersionRange) -> bool: ...

ctx: TransitionContext[SUT, [Version, VersionRange], bool] = TransitionContext()

# Invalid attribute 'pre' instead of 'is_prerelease':
ctx.returns(lambda v, r: v.pre)
"""
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(invalid_code)
            f.flush()
            p = subprocess.run(
                ["uv", "run", "pyright", f.name], capture_output=True, text=True
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('Cannot access attribute "pre"', p.stdout)

        # Invalid return type (string instead of bool)
        invalid_return_type_code = """
from pretense import TransitionContext

class Version:
    major: int

class VersionRange:
    text: str

class SUT:
    def check(self, v: Version, r: VersionRange) -> bool: ...

ctx: TransitionContext[SUT, [Version, VersionRange], bool] = TransitionContext()

# Invalid return type: 'wrong_type' is not bool
ctx.returns(lambda v, r: "wrong_type")
"""
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(invalid_return_type_code)
            f.flush()
            p = subprocess.run(
                ["uv", "run", "pyright", f.name], capture_output=True, text=True
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(
                'No overloads for "returns" match the provided arguments', p.stdout
            )

        # Invalid attribute in consequent
        invalid_consequent_code = """
from pretense import TransitionContext

class Version:
    major: int

class VersionRange:
    text: str

class SUT:
    def check(self, v: Version, r: VersionRange) -> bool: ...

ctx: TransitionContext[SUT, [Version, VersionRange], bool] = TransitionContext()

# Invalid attribute in consequent
ctx.consequent(lambda res, v, r: v.invalid_field)
"""
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(invalid_consequent_code)
            f.flush()
            p = subprocess.run(
                ["uv", "run", "pyright", f.name], capture_output=True, text=True
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('Cannot access attribute "invalid_field"', p.stdout)

        # Invalid attribute in recognize
        invalid_recognize_code = """
from pretense import TransitionContext, Domain

class Version:
    major: int

class VersionRange:
    text: str

class SUT:
    def check(self, v: Version, r: VersionRange) -> bool: ...

ctx: TransitionContext[SUT, [Version, VersionRange], bool] = TransitionContext()

# Invalid attribute in validator
d = Domain[Version](strategy=lambda: Version(), validator=lambda v: v.unknown_field == 1)
ctx.arguments(v=d)
"""
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(invalid_recognize_code)
            f.flush()
            p = subprocess.run(
                ["uv", "run", "pyright", f.name], capture_output=True, text=True
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('Cannot access attribute "unknown_field"', p.stdout)

        valid_code = """
from pretense import TransitionContext

class Version:
    major: int
    is_prerelease: bool

class VersionRange:
    text: str

class SUT:
    def check(self, v: Version, r: VersionRange) -> bool: ...

ctx: TransitionContext[SUT, [Version, VersionRange], bool] = TransitionContext()

# Valid attribute 'is_prerelease':
ctx.returns(lambda v, r: v.is_prerelease)
"""
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(valid_code)
            f.flush()
            p = subprocess.run(
                ["uv", "run", "pyright", f.name], capture_output=True, text=True
            )
            self.assertEqual(p.returncode, 0, f"Expected 0 errors but got:\n{p.stdout}")

    def test_requires_check_and_mode_b_pattern(self) -> None:
        """Verify Mode B RequiresCheck flag collection and fake rejection diagnostics."""
        chk = pretense.RequiresCheck()
        self.assertTrue(chk.ok)
        self.assertEqual(chk.reasons, [])

        self.assertTrue(chk(True, "all good"))
        self.assertTrue(chk.ok)
        self.assertEqual(chk.reasons, [])

        self.assertFalse(chk(False, "capacity full"))
        self.assertFalse(chk.ok)
        self.assertEqual(chk.reasons, ["capacity full"])

        self.assertFalse(chk(False, "system paused"))
        self.assertFalse(chk.ok)
        self.assertEqual(chk.reasons, ["capacity full", "system paused"])

        class BufferService:
            def push(self, item: str) -> None: ...

        class BufferStateMachine(pretense.StateMachine[dict[str, Any]]):
            def __init__(self) -> None:
                super().__init__(state={"items": ["a", "b"], "max": 2})

            @pretense.transition(BufferService.push)
            def push(
                self, ctx: pretense.TransitionContext[BufferService, [str], None]
            ) -> None:
                ctx.requires(
                    lambda check: (
                        check(
                            len(self.state["items"]) < self.state["max"],
                            "buffer capacity reached",
                        ),
                    )
                )
                ctx.arguments(
                    item=pretense.Domain(
                        strategy=lambda: "item", validator=lambda item: True
                    )
                )
                ctx.returns(lambda item: None)
                ctx.update(lambda res, item: self.state["items"].append(item))

        sm = BufferStateMachine()
        fake = sm.as_fake(BufferService)
        # Buffer is already full (len 2 == max 2); push should be rejected with reasons
        with self.assertRaises(pretense.NoMatchingTransitionError) as cm:
            fake.push("c")
        self.assertIn("buffer capacity reached", str(cm.exception))

    def test_ensures_check_assertions_and_diffs(self) -> None:
        """Verify EnsuresCheck assertions, formatted diffs, and singleton lookup."""

        class ServiceA:
            def name(self) -> str:
                return "Alpha"

        class ServiceB:
            def name(self) -> str:
                return "Beta"

        inst_a = ServiceA()
        inst_b = ServiceB()
        chk = pretense.EnsuresCheck({ServiceA: inst_a, ServiceB: inst_b})

        # Basic condition assertion
        chk(True, "should pass")
        with self.assertRaises(AssertionError) as cm:
            chk(False, "condition violated")
        self.assertIn("condition violated", str(cm.exception))

        # Equality assertion with diff formatting
        chk.equal(10, 10, "numbers match")
        with self.assertRaises(AssertionError) as cm:
            chk.equal("actual_val", "expected_val", "values mismatch")
        self.assertIn("values mismatch", str(cm.exception))
        self.assertIn(
            "Expected 'expected_val', but got 'actual_val'", str(cm.exception)
        )

        # Singleton resolution
        self.assertIs(chk.get(ServiceA), inst_a)
        self.assertIs(chk.get(ServiceB), inst_b)

        class UnknownService:
            pass

        with self.assertRaises(KeyError):
            chk.get(UnknownService)

    def test_first_class_ensures_and_update_lifecycle(self) -> None:
        """Verify ensures execution during real tests and omission during fake simulation."""
        from dataclasses import dataclass, field

        @dataclass
        class StoreState:
            entries: dict[str, int] = field(default_factory=dict)

        class RealStore:
            def __init__(self) -> None:
                self.data: dict[str, int] = {}

            def put(self, key: str, val: int) -> int:
                self.data[key] = val
                return val

            def get(self, key: str) -> int:
                return self.data.get(key, 0)

        class StoreStateMachine(pretense.StateMachine[StoreState]):
            def __init__(
                self,
                state: Optional[StoreState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or StoreState(), singletons=singletons)

            @pretense.transition(RealStore.put)
            def put(
                self, ctx: pretense.TransitionContext[RealStore, [str, int], int]
            ) -> None:
                ctx.requires(
                    lambda check: check(
                        len(self.state.entries) < 100, "under max capacity"
                    )
                )
                ctx.arguments(
                    key=pretense.Domain.text(min_size=1, max_size=10),
                    val=pretense.Domain.range(0, 1000),
                )
                ctx.returns(lambda key, val: val)
                ctx.ensures(
                    lambda res, store, check, key, val: (
                        check(
                            store is not None, "Real store must be provided to ensures"
                        ),
                        check.equal(
                            store.get(key),
                            val,
                            "Store must reflect put value immediately",
                        ),
                        check.equal(res, val, "Return value must equal put value"),
                    )
                )
                ctx.update(
                    lambda res, key, val: self.state.entries.__setitem__(key, val)
                )

        # 1. Fake Mode: ensures is omitted!
        sm_fake = StoreStateMachine()
        fake_store = sm_fake.as_fake(RealStore)
        ret = fake_store.put("alpha", 123)
        self.assertEqual(ret, 123)
        self.assertEqual(sm_fake.state.entries["alpha"], 123)

        # 2. Real Mode: ensures is evaluated on the real SUT!
        real_store = RealStore()
        sm_real = StoreStateMachine(singletons={RealStore: real_store})
        ret = sm_real.dispatch_transition("put", "beta", 456)
        self.assertEqual(ret, 456)
        self.assertEqual(real_store.get("beta"), 456)
        self.assertEqual(sm_real.state.entries["beta"], 456)

        # 3. Real Mode with Defective Implementation: ensures catches contract violation!
        class DefectiveStore(RealStore):
            def put(self, key: str, val: int) -> int:
                # Intentionally buggy: does not write to self.data
                return val

        defective_store = DefectiveStore()
        sm_defective = StoreStateMachine(singletons={RealStore: defective_store})
        with self.assertRaises(AssertionError) as cm:
            sm_defective.dispatch_transition("put", "gamma", 789)
        self.assertIn("Store must reflect put value immediately", str(cm.exception))

        # 4. Hypothesis Stateful Fuzzing with ensures:
        fuzz_real = RealStore()
        fuzz_sm = StoreStateMachine(singletons={RealStore: fuzz_real})
        test_case_cls = fuzz_sm.to_hypothesis_test_case()
        run_state_machine_as_test(test_case_cls)

    def test_pretense_engine_singleton(self) -> None:
        """Verify PretenseEngine service registration and basic capabilities."""
        with enter_phase(system):
            engine = get_singleton(pretense.PretenseEngine)
            self.assertIsNotNone(engine)

            config = pretense.PretenseRunnerConfig(
                target_paths=["non_existent_path_to_trigger_empty_discovery"],
                fuzz=False,
                cov=False,
            )
            result = engine.run_suite(config)
            self.assertFalse(result.is_passing)
            self.assertEqual(result.failed, 1)

    def test_pretense_cli_loading_error_and_empty_discovery(self) -> None:
        """Verify CLI exits non-zero on module import error and empty targets."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Broken import test file
            broken_file = Path(tmpdir) / "broken_pretense.py"
            broken_file.write_text(
                "from non_existent_pkg import something\n", encoding="utf-8"
            )
            exit_code = run_pretense_cli([str(broken_file)])
            self.assertNotEqual(exit_code, 0)

            # 2. Empty directory (no test targets)
            empty_dir = Path(tmpdir) / "empty_dir"
            empty_dir.mkdir()
            exit_code = run_pretense_cli([str(empty_dir)])
            self.assertNotEqual(exit_code, 0)

            # 3. Valid test file
            valid_file = Path(tmpdir) / "valid_pretense.py"
            valid_file.write_text(
                "import unittest\n"
                "class DummyTest(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            exit_code = run_pretense_cli([str(valid_file), "--no-fuzz"])
            self.assertEqual(exit_code, 0)

            # 4. Multi-failure test file verifying non-masked failure reporting
            import io
            from contextlib import redirect_stdout

            multi_fail_file = Path(tmpdir) / "multi_fail_pretense.py"
            multi_fail_file.write_text(
                "import unittest\n"
                "class MultiFailTest(unittest.TestCase):\n"
                "    def test_first_failure(self):\n"
                "        self.assertEqual(1, 2, 'First failure msg')\n"
                "    def test_second_failure(self):\n"
                "        self.assertEqual(3, 4, 'Second failure msg')\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                exit_code = run_pretense_cli([str(multi_fail_file), "--no-fuzz"])
            self.assertEqual(exit_code, 1)
            output_str = out.getvalue()
            self.assertIn("test_first_failure", output_str)
            self.assertIn("First failure msg", output_str)
            self.assertIn("test_second_failure", output_str)
            self.assertIn("Second failure msg", output_str)

    def test_interface_pretense_cov_targets_only_self_and_runs_fuzz(self) -> None:
        """Verify --cov on interface pretense measures only the pretense file and keeps fuzzing enabled."""
        import io
        import tempfile
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmpdir:
            part_dir = Path(tmpdir) / "sample_part"
            (part_dir / "lib").mkdir(parents=True)
            (part_dir / "low").mkdir(parents=True)
            (part_dir / "pretense").mkdir(parents=True)

            # Stub interface lib that is never called and raises NotImplementedError
            (part_dir / "lib" / "iface.py").write_text(
                "def uncalled_stub() -> int:\n"
                "    raise NotImplementedError('AUTOFAB TEST STUB')\n",
                encoding="utf-8",
            )
            (part_dir / "low" / "iface_impl.pyi").write_text(
                "class IfaceImpl: ...\n", encoding="utf-8"
            )

            iface_file = part_dir / "pretense" / "iface_pretense.py"
            iface_file.write_text(
                "import unittest\n"
                "def helper(flag: bool) -> int:\n"
                "    if flag:\n"
                "        return 1\n"
                "    return 0\n"
                "class TestIfaceFake(unittest.TestCase):\n"
                "    def test_both_branches(self) -> None:\n"
                "        self.assertEqual(helper(True), 1)\n"
                "        self.assertEqual(helper(False), 0)\n"
                "class FakeIfaceFuzzTest(unittest.TestCase):\n"
                "    settings = None\n"
                "    def runTest(self) -> None:\n"
                "        self.assertEqual(helper(True), 1)\n",
                encoding="utf-8",
            )

            out = io.StringIO()
            with redirect_stdout(out):
                exit_code = run_pretense_cli(
                    [str(iface_file), "--cov", "--threshold", "100.0"]
                )
            output_str = out.getvalue()
            self.assertEqual(exit_code, 0, output_str)
            self.assertIn("FakeIfaceFuzzTest", output_str)
            self.assertIn("iface_pretense.py", output_str)
            self.assertNotIn("lib/iface.py", output_str)

            # Uncovered branch in iface_pretense.py itself must fail 100% coverage
            iface_file.write_text(
                "import unittest\n"
                "def helper(flag: bool) -> int:\n"
                "    if flag:\n"
                "        return 1\n"
                "    return 0\n"
                "class TestIfaceFake(unittest.TestCase):\n"
                "    def test_only_true(self) -> None:\n"
                "        self.assertEqual(helper(True), 1)\n",
                encoding="utf-8",
            )
            out_fail = io.StringIO()
            with redirect_stdout(out_fail):
                fail_code = run_pretense_cli(
                    [str(iface_file), "--cov", "--threshold", "100.0"]
                )
            self.assertEqual(fail_code, 1, out_fail.getvalue())

    def test_strategy_as_value_argument_generation(self) -> None:
        """Verify Hypothesis SearchStrategy instances can be passed directly as values in arguments."""

        @dataclass
        class SampleState:
            values: list[Any] = field(default_factory=list)

        class StrategySm(pretense.StateMachine):
            def __init__(self, state: Optional[SampleState] = None) -> None:
                super().__init__(state=state or SampleState())

            @pretense.transition(name="tuple_with_strategies")
            def step_tuple(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    num=pretense.Domain(
                        strategy=st.integers(min_value=10, max_value=20),
                        validator=lambda x: isinstance(x, int),
                    ),
                    text="fixed_str",
                    flag=st.booleans(),
                )
                ctx.returns(lambda num, text, flag: (num, text, flag))
                ctx.update(lambda res, num, text, flag: self.state.values.append(res))

            @pretense.transition(name="callable_returning_strategies")
            def step_callable(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    num=pretense.Domain(
                        strategy=st.integers(min_value=100, max_value=200),
                        validator=lambda x: isinstance(x, int),
                    ),
                )
                ctx.returns(lambda num: num * 2)

            @pretense.transition(name="single_strategy_direct")
            def step_single(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    num=pretense.Domain(
                        strategy=st.integers(min_value=500, max_value=600),
                        validator=lambda x: isinstance(x, int),
                    ),
                )
                ctx.returns(lambda num: num)

            @pretense.transition(name="callable_accepting_draw")
            def step_draw(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    num=pretense.Domain(
                        strategy=lambda draw: draw(
                            st.integers(min_value=1000, max_value=2000)
                        ),
                        validator=lambda x: isinstance(x, int),
                    ),
                    text=pretense.Domain(
                        strategy="drawn", validator=lambda x: x == "drawn"
                    ),
                )
                ctx.returns(lambda num, text: (num, text))

        sm = StrategySm()

        # 1. Deterministic/example-based evaluation outside Hypothesis
        res1 = sm.dispatch_transition("tuple_with_strategies")
        self.assertIsInstance(res1[0], int)
        self.assertTrue(10 <= res1[0] <= 20)
        self.assertEqual(res1[1], "fixed_str")
        self.assertIsInstance(res1[2], bool)
        self.assertEqual(len(sm.state.values), 1)

        res2 = sm.dispatch_transition("callable_returning_strategies")
        self.assertIsInstance(res2, int)
        self.assertTrue(200 <= res2 <= 400)

        res3 = sm.dispatch_transition("single_strategy_direct")
        self.assertIsInstance(res3, int)
        self.assertTrue(500 <= res3 <= 600)

        res4 = sm.dispatch_transition("callable_accepting_draw")
        self.assertIsInstance(res4[0], int)
        self.assertTrue(1000 <= res4[0] <= 2000)
        self.assertEqual(res4[1], "drawn")

        # 2. Dynamic evaluation inside with_draw context
        draw_calls = []

        def mock_draw(strat: Any) -> Any:
            draw_calls.append(strat)
            return 99

        with pretense.with_draw(mock_draw):
            sm.dispatch_transition("tuple_with_strategies")
            self.assertGreaterEqual(len(draw_calls), 2)  # Two strategies were drawn

    def test_strategy_as_value_hypothesis_fuzzing(self) -> None:
        """Verify RuleBasedStateMachine fuzzer draws dynamic values from strategies as values."""

        class DynamicCalculator:
            def __init__(self) -> None:
                self.history: list[int] = []

            def compute(self, base: int, multiplier: int) -> int:
                val = base * multiplier
                self.history.append(val)
                return val

        @dataclass
        class CalcState:
            history: list[int] = field(default_factory=list)

        class CalculatorStateMachine(pretense.StateMachine):
            def __init__(
                self,
                state: Optional[CalcState] = None,
                singletons: Optional[dict[type, Any]] = None,
            ) -> None:
                super().__init__(
                    state=state or CalcState(), singletons=singletons or {}
                )

            @pretense.transition(DynamicCalculator.compute)
            def step_compute(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    b=pretense.Domain.range(-20, 20),
                    m=pretense.Domain.set([1, 2, 3]),
                )
                ctx.returns(lambda b, m: b * m)
                ctx.ensures(
                    lambda res, calc, check, b, m: (
                        check.equal(res, b * m),
                        check.equal(calc.history[-1], res),
                    )
                )
                ctx.update(lambda res, b, m: self.state.history.append(res))

        calc_sut = DynamicCalculator()
        sm = CalculatorStateMachine(singletons={DynamicCalculator: calc_sut})
        test_case = sm.to_hypothesis_test_case(
            sut_factory=lambda: {DynamicCalculator: calc_sut}
        )
        run_state_machine_as_test(test_case)
        self.assertGreater(len(calc_sut.history), 0)

    def test_domain_primitives(self) -> None:
        """Verify Domain factory methods create valid strategies and analytical validators."""
        # Domain.set
        d_set = pretense.Domain.set(["apple", "banana", "cherry"])
        self.assertTrue(d_set.validate("banana"))
        self.assertFalse(d_set.validate("orange"))

        # Domain.range
        d_range = pretense.Domain.range(1, 10)
        self.assertTrue(d_range.validate(1))
        self.assertTrue(d_range.validate(9))
        self.assertFalse(d_range.validate(0))
        self.assertFalse(d_range.validate(10))
        self.assertFalse(
            d_range.validate(True)
        )  # bool is subclass of int but must be rejected

        # Domain.regex
        d_re = pretense.Domain.regex(r"^\d{3}-[a-z]{2}$")
        self.assertTrue(d_re.validate("123-ab"))
        self.assertFalse(d_re.validate("12-ab"))
        self.assertFalse(d_re.validate(123))

        # Domain.type
        d_float = pretense.Domain.type(float)
        self.assertTrue(d_float.validate(3.14))
        self.assertFalse(d_float.validate("3.14"))

        # Domain.type with subscripted generics
        from typing import Callable, Collection, Sequence

        d_callable = pretense.Domain.type(Callable[[], Any])
        self.assertTrue(d_callable.validate(lambda: None))
        self.assertTrue(d_callable.validate(print))
        self.assertFalse(d_callable.validate("not_a_callable"))

        d_collection = pretense.Domain.type(Collection[str])
        self.assertTrue(d_collection.validate(["a", "b"]))
        self.assertTrue(d_collection.validate({"a"}))
        self.assertTrue(d_collection.validate(("a",)))
        self.assertFalse(d_collection.validate(123))

        # require_arg diagnostic error message
        with self.assertRaises(pretense.PretenseSpecificationError) as ctx:
            pretense.require_arg("ghost", pretense.Domain.regex(r"^[a-c]$"))
        self.assertIn("failed domain validation", str(ctx.exception))

        # Domain.boolean
        d_bool = pretense.Domain.boolean()
        self.assertTrue(d_bool.validate(True))
        self.assertTrue(d_bool.validate(False))
        self.assertFalse(d_bool.validate(1))

        # Domain.text
        d_text = pretense.Domain.text(min_size=2, max_size=5)
        self.assertTrue(d_text.validate("abc"))
        self.assertFalse(d_text.validate("a"))
        self.assertFalse(d_text.validate("abcdef"))
        self.assertFalse(d_text.validate(123))

    def test_domain_of_coercion(self) -> None:
        """Verify Domain.of coerces native Python constructs."""
        d_set = pretense.Domain.of({"a", "b"})
        self.assertTrue(d_set.validate("a"))
        self.assertFalse(d_set.validate("c"))

        d_rng = pretense.Domain.of(range(5, 10))
        self.assertTrue(d_rng.validate(7))
        self.assertFalse(d_rng.validate(4))

        import re

        d_pat = pretense.Domain.of(re.compile(r"^[A-Z]+$"))
        self.assertTrue(d_pat.validate("HELLO"))
        self.assertFalse(d_pat.validate("hello"))

        d_cls = pretense.Domain.of(int)
        self.assertTrue(d_cls.validate(42))
        self.assertFalse(d_cls.validate("42"))

    def test_domain_required_placeholder(self) -> None:
        """Verify Domain.required generates a type-checking placeholder that fails on evaluation."""
        d_req = pretense.Domain.required("missing_param")
        with self.assertRaises(NotImplementedError) as ctx:
            d_req.validate(123)
        self.assertIn("missing_param", str(ctx.exception))

        with self.assertRaises(NotImplementedError) as ctx2:
            strat_fn = d_req.to_strategy()
            strat_fn()
        self.assertIn("missing_param", str(ctx2.exception))

    def test_domain_perturb(self) -> None:
        """Verify Domain.perturb derives relational mutated values from an anchor."""
        anchor = 10
        d_pert = pretense.Domain.perturb(
            anchor,
            mutations=[
                lambda a: a + 1,
                lambda a: a + 2,
            ],
            validator=lambda val: val in (11, 12),
        )
        self.assertTrue(d_pert.validate(11))
        self.assertTrue(d_pert.validate(12))
        self.assertFalse(d_pert.validate(10))
        self.assertFalse(d_pert.validate(13))

        # Generation resolves mutation
        draw_fn = lambda s: lambda a: a + 1
        val = d_pert.strategy(draw_fn)
        self.assertEqual(val, 11)

    def test_dependent_domains_and_fake_adapter_dispatch(self) -> None:
        """Verify dependent domains validate and generate across relational arguments in fake dispatch."""

        class ComparatorProto:
            def is_less(self, a: int, b: int) -> bool: ...

        @dataclass
        class CompState:
            comparisons: list[tuple[int, int]] = field(default_factory=list)

        class ComparatorStateMachine(pretense.StateMachine):
            def __init__(
                self,
                state: Optional[CompState] = None,
                singletons: Optional[dict[type, Any]] = None,
            ) -> None:
                super().__init__(
                    state=state or CompState(), singletons=singletons or {}
                )

            @pretense.transition(ComparatorProto.is_less)
            def step_less(self, ctx: pretense.TransitionContext) -> None:
                ctx.arguments(
                    a=pretense.Domain.range(0, 10),
                    b=lambda a: pretense.Domain.range(a + 1, 20),
                )
                ctx.returns(lambda a, b: True)
                ctx.ensures(lambda res, comp, check, a, b: check.equal(res, True))
                ctx.update(lambda res, a, b: self.state.comparisons.append((a, b)))

        class ComparatorSut:
            def __init__(self) -> None:
                self.calls: list[tuple[int, int]] = []

            def is_less(self, a: int, b: int) -> bool:
                self.calls.append((a, b))
                return a < b

        sut = ComparatorSut()
        sm = ComparatorStateMachine(singletons={ComparatorProto: sut})
        fake = sm.as_fake(ComparatorProto)

        # Valid relational call matches and updates state
        res = fake.is_less(3, 8)
        self.assertTrue(res)
        self.assertEqual(sm.state.comparisons, [(3, 8)])

        # Keyword arguments call also matches
        res_kw = fake.is_less(a=2, b=5)
        self.assertTrue(res_kw)
        self.assertEqual(sm.state.comparisons, [(3, 8), (2, 5)])

        # Non-matching relational arguments (b <= a) fail transition lookup
        with self.assertRaises(pretense.NoMatchingTransitionError):
            fake.is_less(5, 2)

        with self.assertRaises(pretense.NoMatchingTransitionError):
            fake.is_less(5, 5)

        # Fuzzing test case generation executes cleanly
        test_case = sm.to_hypothesis_test_case(
            sut_factory=lambda: {ComparatorProto: sut}
        )
        run_state_machine_as_test(test_case)
        self.assertGreater(len(sut.calls), 0)

    def test_require_custom_specification_error(self) -> None:
        """Verify require raises designated zero-argument PretenseSpecificationError subclass upon violation."""

        class CustomUnderflowError(pretense.PretenseSpecificationError):
            pass

        # When condition is True, no error is raised
        pretense.require(True, CustomUnderflowError)
        pretense.requires(True, exc_class=CustomUnderflowError)

        # When condition is False, raises zero-argument custom error
        with self.assertRaises(CustomUnderflowError) as ctx:
            pretense.require(False, CustomUnderflowError)
        self.assertIsInstance(ctx.exception, pretense.PretenseSpecificationError)

        # Also supports exc_class keyword
        with self.assertRaises(CustomUnderflowError):
            pretense.requires(False, "reason string", exc_class=CustomUnderflowError)

    def test_generic_domains_and_require_arg(self) -> None:
        """Scenario 4.9: Verify generic domains, combinators, and require_arg validation."""
        # require_arg scalar domains
        pretense.require_arg("hello", pretense.Domain.text())
        pretense.require_arg(42, pretense.Domain.integers())
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg(-5, pretense.Domain.integers(min_value=0))
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg("not_an_int", pretense.Domain.integers())  # type: ignore[arg-type]
        empty_int_dom = pretense.Domain.integers(min_value=1, max_value=0)
        self.assertFalse(empty_int_dom.validate(0))
        self.assertFalse(empty_int_dom.validate(1))

        # Domain.list_of
        list_dom = pretense.Domain.list_of(pretense.Domain.integers())
        self.assertTrue(list_dom.validate([1, 2, 3]))
        self.assertFalse(list_dom.validate(["a", "b"]))
        self.assertFalse(list_dom.validate("not_a_list"))

        # Domain.set_of
        set_dom = pretense.Domain.set_of(pretense.Domain.text())
        self.assertTrue(set_dom.validate({"alpha", "beta"}))
        self.assertFalse(set_dom.validate({1, 2}))

        # Domain.mapping_of
        map_dom = pretense.Domain.mapping_of(
            pretense.Domain.text(), pretense.Domain.integers()
        )
        self.assertTrue(map_dom.validate({"a": 1, "b": 2}))
        self.assertFalse(map_dom.validate({"a": "not_an_int"}))

        # Domain.optional
        opt_dom = pretense.Domain.optional(pretense.Domain.text())
        self.assertTrue(opt_dom.validate(None))
        self.assertTrue(opt_dom.validate("hello"))
        self.assertFalse(opt_dom.validate(42))

        # Domain.collection (accepts tuple, set, list; rejects str/bytes)
        col_dom = pretense.Domain.collection(pretense.Domain.text(min_size=1))
        self.assertTrue(col_dom.validate(("alpha",)))
        self.assertTrue(col_dom.validate(["alpha", "beta"]))
        self.assertTrue(col_dom.validate({"alpha"}))
        self.assertFalse(col_dom.validate("alpha"))
        self.assertFalse(col_dom.validate(b"alpha"))
        self.assertFalse(col_dom.validate(("",)))

        # Domain.mapping (accepts MappingProxyType and dict)
        from types import MappingProxyType

        mapping_dom = pretense.Domain.mapping(
            pretense.Domain.text(), pretense.Domain.integers()
        )
        self.assertTrue(mapping_dom.validate(MappingProxyType({"a": 1})))
        self.assertTrue(mapping_dom.validate({"a": 1}))
        self.assertFalse(mapping_dom.validate({"a": "bad"}))

        # Domain.none
        none_dom = pretense.Domain.none()
        self.assertTrue(none_dom.validate(None))
        self.assertFalse(none_dom.validate("hello"))

    def test_require_arg_fuzz_domain(self) -> None:
        """Scenario 4.7: Verify require_arg with fuzz_domain override."""
        from pretense import Domain, StateMachine, require_arg, transition
        from support.lib.lifecycle import SystemTier, Singleton

        # 1. Direct validation with fuzz_domain parameter
        require_arg(
            100,
            Domain.integers(min_value=0),
            fuzz_domain=Domain.integers(min_value=0, max_value=5),
        )
        with self.assertRaises(pretense.PretenseSpecificationError):
            require_arg(
                -1,
                Domain.integers(min_value=0),
                fuzz_domain=Domain.integers(min_value=0, max_value=5),
            )

        # 2. State machine transition with fuzz_domain override
        class DummySvc(Singleton[SystemTier]):
            def run(self, count: int) -> int:
                return count

        class DummySM(StateMachine):
            @transition(DummySvc.run)
            def run(self, count: int) -> None:
                require_arg(
                    count,
                    Domain.integers(min_value=0),
                    fuzz_domain=Domain.integers(min_value=0, max_value=5),
                )
                ret = self.inner_run(count)
                assert ret == count

            def inner_run(self, count: int) -> int:
                return count

        sm = DummySM()
        trans = sm.transitions[0]
        args_fn = getattr(trans, "args_fn", None)
        self.assertIsNotNone(args_fn)
        assert args_fn is not None
        # Test generation draws strictly within fuzz_domain [0..5]
        for _ in range(20):
            drawn = args_fn(sm.state, sm)
            self.assertIsNotNone(drawn)
            self.assertTrue(
                0 <= drawn[0] <= 5, f"Expected 0 <= count <= 5, got {drawn[0]}"
            )
        # Test non-generation validates values up to canonical domain (e.g. 50 is valid)
        self.assertEqual(args_fn(sm.state, sm, 50), (50,))
        # Negative value fails validation
        self.assertIsNone(args_fn(sm.state, sm, -5))

    def test_collaborator_seeding_in_hypothesis_fuzzing(self) -> None:
        """Verify that collaborator seeding transitions are compiled and executable by Hypothesis."""
        from dataclasses import dataclass, field
        from pretense import (
            Domain,
            StateMachine,
            compile_hypothesis_test_case,
            require,
            require_arg,
            sut,
            synthesize_fake,
            transition,
        )

        @dataclass
        class QueueCollabState:
            pending_items: list[str] = field(default_factory=list)

        class QueueCollabStateMachine(StateMachine[QueueCollabState]):
            def __init__(
                self,
                state: Optional[QueueCollabState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(
                    state=state or QueueCollabState(), singletons=singletons
                )

            @transition.seeding
            def seed_pending(self, item: str) -> None:
                require_arg(item, Domain.sampled_from(["x", "y", "z"]))
                self.state.pending_items.append(item)

        FakeQueue = synthesize_fake(QueueCollabStateMachine)

        @dataclass
        class WorkerTargetState:
            processed: list[str] = field(default_factory=list)

        class WorkerTargetStateMachine(StateMachine[WorkerTargetState]):
            def __init__(
                self,
                state: Optional[WorkerTargetState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(
                    state=state or WorkerTargetState(), singletons=singletons
                )

            @transition(name="fetch")
            def fetch(self) -> str:
                # Expects a collaborator fake with pending items
                collab = sut(FakeQueue)
                require(len(collab.state.pending_items) > 0)
                item = collab.state.pending_items.pop(0)
                self.state.processed.append(item)
                return item

        fake_q = FakeQueue()

        def make_worker_sut() -> Any:
            class RealWorker:
                def fetch(self) -> str:
                    return fake_q.state.pending_items.pop(0)

            return RealWorker()

        proto = WorkerTargetStateMachine(singletons={FakeQueue: fake_q})
        CompiledFuzz = compile_hypothesis_test_case(
            proto=proto,
            collaborators=[QueueCollabStateMachine],
            sut_factory=make_worker_sut,
            initial_state_factory=WorkerTargetState,
            name="CollaboratorSeedingFuzzTest",
        )

        # Verify collaborator seeding rule exists on the compiled state machine
        self.assertTrue(
            hasattr(CompiledFuzz, "step_collab_QueueCollabStateMachine_seed_pending")
        )

        # Run state machine instance directly
        sm_runner = CompiledFuzz()
        self.assertEqual(len(fake_q.state.pending_items), 0)
        # Execute collaborator seeding step
        getattr(sm_runner, "step_collab_QueueCollabStateMachine_seed_pending")()
        self.assertEqual(len(fake_q.state.pending_items), 1)

        # Run Hypothesis TestCase fuzzing
        CompiledFuzz.TestCase().runTest()

    def test_inter_interface_state_requirements_and_assertions(self) -> None:
        """Verify that an interface state machine can express requirements and assertions on collaborator state models."""
        from dataclasses import dataclass, field
        from pretense import (
            Domain,
            StateMachine,
            compile_hypothesis_test_case,
            require,
            require_arg,
            sut,
            synthesize_fake,
            transition,
        )

        @dataclass
        class VaultState:
            balance: int = 0
            is_active: bool = True

        class VaultStateMachine(StateMachine[VaultState]):
            def __init__(
                self,
                state: Optional[VaultState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or VaultState(), singletons=singletons)

            @transition.seeding
            def seed_deposit(self, amount: int) -> None:
                require_arg(amount, Domain.range(10, 100))
                self.state.balance += amount

        FakeVault = synthesize_fake(VaultStateMachine)
        fake_vault = FakeVault()

        @dataclass
        class AllocatorState:
            allocated_total: int = 0

        class AllocatorStateMachine(StateMachine[AllocatorState]):
            def __init__(
                self,
                state: Optional[AllocatorState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or AllocatorState(), singletons=singletons)

            @transition(name="allocate")
            def allocate(self, amount: int) -> int:
                # 1. Express requirement on collaborator via sut(FakeVault):
                require(sut(FakeVault).state.is_active)
                require(sut(FakeVault).state.balance >= 1)
                require_arg(
                    amount,
                    Domain.range(1, max(1, min(10, sut(FakeVault).state.balance))),
                )

                # 2. Mutate collaborator fake directly
                vault = sut(FakeVault)
                old_bal = vault.state.balance
                vault.state.balance -= amount

                # 3. Assert on collaborator fake
                assert vault.state.balance == old_bal - amount
                self.state.allocated_total += amount
                return amount

        proto = AllocatorStateMachine(singletons={FakeVault: fake_vault})

        def make_allocator_sut() -> Any:
            class RealAllocator:
                def allocate(self, amount: int) -> int:
                    fake_vault.state.balance -= amount
                    return amount

            return RealAllocator()

        CompiledFuzz = compile_hypothesis_test_case(
            proto=proto,
            collaborators=[VaultStateMachine],
            sut_factory=make_allocator_sut,
            initial_state_factory=AllocatorState,
            name="InterInterfaceFuzzTest",
        )

        # Execute direct runner steps
        sm_runner = CompiledFuzz()
        self.assertEqual(fake_vault.state.balance, 0)
        # Seed deposit
        getattr(sm_runner, "step_collab_VaultStateMachine_seed_deposit")(amount=50)
        self.assertEqual(fake_vault.state.balance, 50)
        # Allocate
        ret = getattr(sm_runner, "step_allocate")(amount=5)
        self.assertEqual(fake_vault.state.balance, 45)

        # Run Hypothesis fuzzing
        CompiledFuzz.TestCase().runTest()

    def test_multi_interface_state_machine_composition(self) -> None:
        """Verify that an implementation pseudo-state machine can inherit multiple interface state machines."""
        from typing import Generic, TypeVar
        from dataclasses import dataclass, field
        from pretense import (
            Domain,
            StateMachine,
            call_target,
            compile_hypothesis_test_case,
            require,
            require_arg,
            sut,
            transition,
        )

        @dataclass
        class ReaderState:
            read_count: int = 0

        R_T = TypeVar("R_T", bound=ReaderState)

        class ReaderStateMachine(Generic[R_T], StateMachine[R_T]):
            def __init__(
                self,
                state: Optional[R_T] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or ReaderState(), singletons=singletons)

            @transition(name="read")
            def read(self) -> str:
                self.state.read_count += 1
                return "data"

        @dataclass
        class WriterState:
            written_count: int = 0

        W_T = TypeVar("W_T", bound=WriterState)

        class WriterStateMachine(Generic[W_T], StateMachine[W_T]):
            def __init__(
                self,
                state: Optional[W_T] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                super().__init__(state=state or WriterState(), singletons=singletons)

            @transition(name="write")
            def write(self, payload: str) -> None:
                require_arg(payload, Domain.sampled_from(["a", "b", "c"]))
                self.state.written_count += 1

        @dataclass
        class CombinedBufferState(ReaderState, WriterState):
            pass

        class CombinedBufferImplPseudoStateMachine(
            ReaderStateMachine[CombinedBufferState],
            WriterStateMachine[CombinedBufferState],
        ):
            def __init__(
                self,
                state: Optional[CombinedBufferState] = None,
                singletons: Optional[dict[type[Any], Any]] = None,
            ) -> None:
                c_state = state or CombinedBufferState()
                super().__init__(state=c_state, singletons=singletons)

            @transition(name="read")
            def read(self) -> str:
                target = sut(RealBuffer)
                ret = call_target(target.read())
                self.state.read_count += 1
                return ret

            @transition(name="write")
            def write(self, payload: str) -> None:
                require_arg(payload, Domain.sampled_from(["a", "b", "c"]))
                target = sut(RealBuffer)
                call_target(target.write(payload))
                self.state.written_count += 1

        class RealBuffer:
            def __init__(self) -> None:
                self.reads = 0
                self.writes = 0

            def read(self) -> str:
                self.reads += 1
                return "data"

            def write(self, payload: str) -> None:
                self.writes += 1

        buf_sut = RealBuffer()
        proto = CombinedBufferImplPseudoStateMachine(singletons={RealBuffer: buf_sut})

        CompiledFuzz = compile_hypothesis_test_case(
            proto=proto,
            sut_factory=lambda: buf_sut,
            initial_state_factory=CombinedBufferState,
            name="MultiInterfaceFuzzTest",
        )

        # Verify that transitions from both Reader and Writer are present
        self.assertTrue(hasattr(CompiledFuzz, "step_read"))
        self.assertTrue(hasattr(CompiledFuzz, "step_write"))

        # Execute direct runner steps
        sm_runner = CompiledFuzz()
        getattr(sm_runner, "step_write")(payload="a")
        self.assertEqual(buf_sut.writes, 1)
        getattr(sm_runner, "step_read")()
        self.assertEqual(buf_sut.reads, 1)

        # Run Hypothesis fuzzing
        CompiledFuzz.TestCase().runTest()

    def test_implementation_pseudo_state_machine_executes_base_interface_transition_mutations(
        self,
    ) -> None:
        """Requirement: Overridden transitions in an implementation pseudo-state machine MUST execute
        the base interface transition's model state mutations and parameter domains while delegating to the
        real SUT via inner transitions during Hypothesis fuzzing."""

        @dataclass
        class CounterState:
            initialized: bool = True
            count: int = 0
            items: list[str] = field(default_factory=list)

        class CounterStateMachine(pretense.StateMachine[CounterState]):
            @pretense.transition(name="add_item")
            def add_item(self, item: str) -> None:
                pretense.require(self.state.initialized)
                pretense.require_arg(
                    item, pretense.Domain.sampled_from(["alpha", "beta", "gamma"])
                )
                ret = self.inner_add_item(item)
                self.state.count += 1
                self.state.items.append(item)
                assert ret is None

            def inner_add_item(self, item: str) -> None:
                return None

        class RealCounter:
            def __init__(self) -> None:
                self.sut_count = 0
                self.sut_items: list[str] = []

            def add_item(self, item: str) -> None:
                self.sut_count += 1
                self.sut_items.append(item)

        class CounterImplPseudoStateMachine(CounterStateMachine):
            def inner_add_item(self, item: str) -> Any:
                super().inner_add_item(item)
                target = pretense.sut(RealCounter)
                ret = target.add_item(item)
                return ret

        counter_sut = RealCounter()
        proto = CounterImplPseudoStateMachine(singletons={RealCounter: counter_sut})

        CompiledFuzz = compile_hypothesis_test_case(
            proto=proto,
            sut_factory=lambda: counter_sut,
            initial_state_factory=CounterState,
            name="CounterFuzzTest",
        )

        runner = CompiledFuzz()
        self.assertEqual(runner.sm.state.count, 0)
        self.assertEqual(counter_sut.sut_count, 0)

        # Execute direct step
        getattr(runner, "step_add_item")(item="alpha")
        # Verify BOTH model state and SUT state were updated in lockstep:
        self.assertEqual(runner.sm.state.count, 1)
        self.assertEqual(runner.sm.state.items, ["alpha"])
        self.assertEqual(counter_sut.sut_count, 1)
        self.assertEqual(counter_sut.sut_items, ["alpha"])

        # Run Hypothesis fuzzing on real SUT
        CompiledFuzz.TestCase().runTest()
        self.assertGreaterEqual(runner.sm.state.count, 1)
        self.assertGreaterEqual(counter_sut.sut_count, 1)

    def test_raises_synthesizes_multi_arg_dataclass_exception_in_fake_mode(
        self,
    ) -> None:
        @dataclass
        class MultiArgError(Exception):
            message: str
            raw_text: str
            packages: tuple[str, ...]

        with self.assertRaises(MultiArgError) as ctx:
            with pretense.raises(MultiArgError):
                pass
        self.assertEqual(ctx.exception.packages, ())
        self.assertEqual(ctx.exception.raw_text, "<mock_raw_text>")

    def test_checked_adapter_violating_contract_violation_modes(self) -> None:
        """Verify CheckedAdapter.violating bypasses preconditions, asserts SUT raises error, and enforces terminal state."""

        class ContractViolationError(Exception):
            pass

        class TargetService:
            def __init__(self) -> None:
                self.value: int = 0
                self.cleaned_up: bool = False

            def set_positive(self, val: int) -> int:
                if val <= 0:
                    raise ContractViolationError(f"Value must be positive, got {val}")
                self.value = val
                return self.value

            def cleanup(self) -> None:
                self.cleaned_up = True

        @dataclass
        class ServiceState:
            value: int = 0

        class ServiceStateMachine(pretense.StateMachine[ServiceState]):
            def make_initial_state(self) -> ServiceState:
                return ServiceState()

            @pretense.transition(TargetService.set_positive)
            def set_positive(self, val: int) -> int:
                pretense.require(val > 0, error=ContractViolationError)
                pretense.require_arg(
                    val,
                    pretense.Domain.integers(min_value=1),
                    error=ContractViolationError,
                )
                ret = self.inner_set_positive(val)
                self.state.value = ret
                return ret

            def inner_set_positive(self, val: int) -> int:
                return val

        class ServiceImplPseudoStateMachine(ServiceStateMachine):
            def inner_set_positive(self, val: int) -> int:
                target = pretense.sut(TargetService)
                return target.set_positive(val)

        class BrokenTarget:
            def set_positive(self, val: int) -> int:
                raise UnexpectedError("internal crash")

        class UnexpectedError(Exception):
            pass

        class BrokenImplPseudoStateMachine(ServiceStateMachine):
            def inner_set_positive(self, val: int) -> int:
                target = pretense.sut(BrokenTarget)
                return target.set_positive(val)

        # 1. Direct call under violating(ContractViolationError)
        sut1 = TargetService()
        sm1 = ServiceImplPseudoStateMachine()
        checked1 = sm1.bind(sut1)
        # Normal call works
        checked1.set_positive(10)
        self.assertEqual(sut1.value, 10)
        # Violating call bypasses require/require_arg, executes SUT, catches error, marks terminal
        exc = checked1.violating(ContractViolationError, match="positive").set_positive(
            -5
        )
        self.assertIsInstance(exc, ContractViolationError)
        self.assertIn("positive", str(exc))

        # Subsequent call fails because checked adapter is now terminal
        with self.assertRaises(pretense.PretenseSpecificationError):
            checked1.set_positive(20)

        # Lifecycle method teardown/cleanup is permitted as no-op or passes through
        checked1.cleanup()

        # 2. Context manager usage with violating(ContractViolationError)
        sut2 = TargetService()
        sm2 = ServiceImplPseudoStateMachine()
        checked2 = sm2.bind(sut2)
        with checked2.violating(ContractViolationError, match="positive"):
            checked2.set_positive(-1)
        # Terminal after context manager exit
        with self.assertRaises(pretense.PretenseSpecificationError):
            checked2.set_positive(5)

        # 3. Violating fails if SUT does not raise
        sut3 = TargetService()
        sm3 = ServiceImplPseudoStateMachine()
        checked3 = sm3.bind(sut3)
        with self.assertRaises(AssertionError) as err_ctx:
            checked3.violating(ContractViolationError).set_positive(5)
        self.assertIn("Expected contract violation", str(err_ctx.exception))

        # 4. Violating accepts any non-AssertionError Exception raised by SUT
        sut4 = BrokenTarget()
        sm4 = BrokenImplPseudoStateMachine()
        checked4 = sm4.bind(sut4)
        raised4 = checked4.violating(ContractViolationError).set_positive(-1)
        self.assertIsInstance(raised4, UnexpectedError)

        # 5. Violating fails if match pattern is not in exception message
        sut5 = TargetService()
        sm5 = ServiceImplPseudoStateMachine()
        checked5 = sm5.bind(sut5)
        with self.assertRaises(AssertionError) as err_ctx:
            checked5.violating(
                ContractViolationError, match="nonexistent text"
            ).set_positive(-1)
        self.assertIn("does not match pattern", str(err_ctx.exception))

    def test_prioritize_exception_group_selects_shortest_sub_exception(self) -> None:
        """Requirement: MUST prioritize the shortest sub-exception trace in an ExceptionGroup."""
        raw_eg = (
            "+ Exception Group Traceback (most recent call last):\n"
            '  |   File "runner.py", line 10, in run\n'
            "  | ExceptionGroup: Hypothesis found 3 distinct failures. (3 sub-exceptions)\n"
            "  +-+---------------- 1 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "long.py", line 100, in test_long\n'
            '    |   File "long.py", line 101, in step1\n'
            '    |   File "long.py", line 102, in step2\n'
            '    |   File "long.py", line 103, in step3\n'
            "    | AssertionError: long failure\n"
            "    +---------------- 2 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "short.py", line 20, in test_short\n'
            "    | AssertionError: short failure\n"
            "    +---------------- 3 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "medium.py", line 50, in test_medium\n'
            '    |   File "medium.py", line 51, in step1\n'
            "    | AssertionError: medium failure\n"
        )
        res = pretense_impl._prioritize_exception_group_trace(raw_eg)
        self.assertIn("Prioritizing shortest unique failure (2/3)", res)
        self.assertIn("AssertionError: short failure", res)
        self.assertNotIn("AssertionError: long failure", res)

    def test_prioritize_exception_group_deduplicates_equivalent_failures(self) -> None:
        """Requirement: MUST deduplicate equivalent failure traces ending in the same exception and location."""
        raw_eg = (
            "+ Exception Group Traceback (most recent call last):\n"
            '  |   File "runner.py", line 10, in run\n'
            "  | ExceptionGroup: Hypothesis found 3 distinct failures. (3 sub-exceptions)\n"
            "  +-+---------------- 1 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "lib.py", line 50, in get_node\n'
            "    | NodeNotFoundError: Node 'n1' not found\n"
            "    +---------------- 2 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "lib.py", line 10, in step\n'
            '    |   File "lib.py", line 50, in get_node\n'
            "    | NodeNotFoundError: Node 'n1' not found\n"
            "    +---------------- 3 ----------------\n"
            "    | Traceback (most recent call last):\n"
            '    |   File "other.py", line 20, in add_node\n'
            "    | DuplicateNodeError: duplicate\n"
        )
        res = pretense_impl._prioritize_exception_group_trace(raw_eg)
        self.assertIn("across 2 unique defect signatures", res)
        self.assertIn("Shortest Trace: NodeNotFoundError in lib.py:get_node", res)

    def test_format_prioritized_failure_details_orders_by_length(self) -> None:
        """Requirement: MUST sort multiple test failures so shortest traceback appears first."""
        long_tb = (
            "Traceback:\n"
            + "\n".join(f"  line {i}" for i in range(20))
            + "\nAssertionError: long"
        )
        short_tb = "Traceback:\n  line 1\nAssertionError: short"
        errors = [("test_long", long_tb), ("test_short", short_tb)]
        formatted = pretense_impl.format_prioritized_failure_details(errors)
        # test_short must appear before test_long
        pos_short = formatted.find("=== test_short ===")
        pos_long = formatted.find("=== test_long ===")
        self.assertTrue(pos_short != -1 and pos_long != -1)
        self.assertLess(pos_short, pos_long)

    def test_format_prioritized_failure_details_strips_hypothesis_draw_noise(self) -> None:
        """Requirement: MUST strip noisy Hypothesis 'Draw N: ...' lines from failure tracebacks."""
        tb = (
            "Traceback (most recent call last):\n"
            "  File \"foo.py\", line 10, in bar\n"
            "TypeError: 'int' object is not iterable\n"
            "Failing test case: <state machine>\n"
            "state = FakeSolverFuzzTest()\n"
            "Draw 1: 1\n"
            "Draw 2: ()\n"
            "    | Draw 3: 42\n"
            "state.rule_method(data=data(...))\n"
            "state.teardown()"
        )
        formatted = pretense_impl.format_prioritized_failure_details([("test_fuzz", tb)])
        self.assertIn("TypeError: 'int' object is not iterable", formatted)
        self.assertNotIn("Draw 1:", formatted)
        self.assertNotIn("Draw 2:", formatted)
        self.assertNotIn("Draw 3:", formatted)

    def test_require_env_fake_synthesis_and_operation(self) -> None:
        """Requirement: require_env raises operational exception when condition is False in fake mode."""
        from pretense import StateMachine, require_env, synthesize_fake, transition

        class NetworkException(Exception):
            pass

        @dataclass
        class SyncState:
            network_is_down: bool = False
            synced: list[str] = field(default_factory=list)

        class SyncStateMachine(StateMachine[SyncState]):
            def __init__(self, state: Optional[SyncState] = None) -> None:
                super().__init__(state=state or SyncState())

            @transition.seeding
            def seed_network_down(self) -> None:
                self.state.network_is_down = True

            @transition(name="sync")
            def sync(self, payload: str) -> str:
                require_env(not self.state.network_is_down, NetworkException, "network is down")
                ret = self.inner_sync(payload)
                self.state.synced.append(payload)
                return ret

            def inner_sync(self, payload: str) -> str:
                return f"fake_synced_{payload}"

        FakeSync = synthesize_fake(SyncStateMachine)
        fake = FakeSync()

        # Healthy operation succeeds
        self.assertEqual(fake.sync("msg1"), "fake_synced_msg1")
        self.assertEqual(fake.state.synced, ["msg1"])

        # Seed network down -> operational exception raised
        fake.seed_network_down()
        with self.assertRaises(NetworkException) as cm:
            fake.sync("msg2")
        self.assertIn("network is down", str(cm.exception))
        # State was not mutated after exception
        self.assertEqual(fake.state.synced, ["msg1"])

    def test_require_env_and_bind_with_checked_adapter(self) -> None:
        """Requirement: bind connects virtual state to collaborator state, verifying SUT exception raising."""
        from pretense import StateMachine, require_env, sut, synthesize_fake, transition

        class RemoteClientException(Exception):
            pass

        class SyncException(Exception):
            pass

        @dataclass
        class ClientState:
            is_disconnected: bool = False

        class ClientStateMachine(StateMachine[ClientState]):
            def __init__(self, state: Optional[ClientState] = None) -> None:
                super().__init__(state=state or ClientState())

            @transition.seeding
            def seed_disconnect(self) -> None:
                self.state.is_disconnected = True

            @transition(name="send")
            def send(self, data: str) -> str:
                require_env(not self.state.is_disconnected, RemoteClientException, "client disconnected")
                return self.inner_send(data)

            def inner_send(self, data: str) -> str:
                return f"sent_{data}"

            @transition(name="is_network_healthy")
            def is_network_healthy(self) -> bool:
                return not self.state.is_disconnected

        @dataclass
        class ManagerState:
            network_is_down: bool = False
            items: list[str] = field(default_factory=list)

        class ManagerStateMachine(StateMachine[ManagerState]):
            def __init__(self, state: Optional[ManagerState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or ManagerState(), singletons=singletons)

            @transition(name="sync_item")
            def sync_item(self, item: str) -> str:
                require_env(self.inner_is_network_healthy(), SyncException, "sync failed")
                ret = self.inner_sync_item(item)
                self.state.items.append(item)
                return ret

            def inner_is_network_healthy(self) -> bool:
                return not self.state.network_is_down

            def inner_sync_item(self, item: str) -> str:
                return f"fake_mgr_{item}"

        # Real Client implementation
        class RealClient:
            def __init__(self) -> None:
                self.disconnected = False

            def is_network_healthy(self) -> bool:
                return not self.disconnected

            def send(self, data: str) -> str:
                if self.disconnected:
                    raise RemoteClientException("client disconnected")
                return f"real_sent_{data}"

        # Real Manager delegating to client
        class RealManager:
            def __init__(self, client: RealClient) -> None:
                self.client = client

            def sync_item(self, item: str) -> str:
                try:
                    return self.client.send(item)
                except RemoteClientException as e:
                    raise SyncException("sync failed") from e

        # Bad Manager swallowing exception
        class BadManager:
            def __init__(self, client: RealClient) -> None:
                self.client = client

            def sync_item(self, item: str) -> str:
                try:
                    return self.client.send(item)
                except RemoteClientException:
                    return "swallowed"

        class ManagerImplPseudoStateMachine(ManagerStateMachine):
            def __init__(self, state: Optional[ManagerState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or ManagerState(), singletons=singletons)

            def inner_is_network_healthy(self) -> bool:
                return sut(RealClient).is_network_healthy()

            def inner_sync_item(self, item: str) -> str:
                return sut(RealManager).sync_item(item)

        class BadManagerImplPseudoStateMachine(ManagerStateMachine):
            def __init__(self, state: Optional[ManagerState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or ManagerState(), singletons=singletons)

            def inner_is_network_healthy(self) -> bool:
                return sut(RealClient).is_network_healthy()

            def inner_sync_item(self, item: str) -> str:
                return sut(BadManager).sync_item(item)

        # Case 1: Real Manager correctly propagating exception
        real_client = RealClient()
        real_mgr = RealManager(real_client)
        client_fake = synthesize_fake(ClientStateMachine)()
        singletons = {RealManager: real_mgr, RealClient: client_fake}

        mgr_sm = ManagerImplPseudoStateMachine(singletons=singletons)
        checked = mgr_sm.as_checked(RealManager, real_mgr)

        # Healthy sync succeeds
        self.assertEqual(checked.sync_item("alpha"), "real_sent_alpha")

        # sut_state also resolves CheckedAdapter collaborators in direct checked dispatch
        client_sm = ClientStateMachine()
        checked_client = client_sm.as_checked(RealClient, real_client)
        mgr_checked_collab = ManagerImplPseudoStateMachine(
            singletons={RealManager: real_mgr, RealClient: checked_client}
        )
        checked_collab_mgr = mgr_checked_collab.as_checked(RealManager, real_mgr)
        self.assertEqual(checked_collab_mgr.sync_item("delta"), "real_sent_delta")

        # Disconnect client fake -> require_env delegates to sut_state(ClientState) during checked dispatch
        client_fake.seed_disconnect()
        real_client.disconnected = True

        with self.assertRaises(SyncException):
            checked.sync_item("beta")

        # Case 2: Bad Manager swallowing exception -> AssertionError from CheckedAdapter
        bad_mgr = BadManager(real_client)
        singletons_bad = {BadManager: bad_mgr, RealClient: client_fake}
        bad_sm = BadManagerImplPseudoStateMachine(singletons=singletons_bad)
        checked_bad = bad_sm.as_checked(BadManager, bad_mgr)

        with self.assertRaises(AssertionError) as cm:
            checked_bad.sync_item("gamma")
        self.assertIn("Contracted Operational Exception Missing", str(cm.exception))

    def test_require_env_and_bind_hypothesis_fuzzing(self) -> None:
        """Requirement: Hypothesis fuzzing executes collaborator seeding, suppresses target seeding, and tolerates contracted require_env exceptions."""
        from pretense import StateMachine, compile_hypothesis_test_case, require_env, sut, synthesize_fake, transition

        class NetworkException(Exception):
            pass

        @dataclass
        class RemoteState:
            is_down: bool = False

        class RemoteStateMachine(StateMachine[RemoteState]):
            def __init__(self, state: Optional[RemoteState] = None) -> None:
                super().__init__(state=state or RemoteState())

            @transition.seeding
            def seed_network_down(self) -> None:
                self.state.is_down = True

            @transition(name="ping")
            def ping(self) -> bool:
                require_env(not self.state.is_down, NetworkException, "network down")
                return self.inner_ping()

            def inner_ping(self) -> bool:
                return True

            @transition(name="is_network_healthy")
            def is_network_healthy(self) -> bool:
                return not self.state.is_down

        @dataclass
        class AppState:
            network_is_down: bool = False
            pings: int = 0

        class AppStateMachine(StateMachine[AppState]):
            def __init__(self, state: Optional[AppState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or AppState(), singletons=singletons)

            @transition.seeding
            def seed_target_down(self) -> None:
                # Target's own seeding transition - MUST be suppressed in impl fuzzing
                self.state.network_is_down = True

            @transition(name="check_status")
            def check_status(self) -> bool:
                require_env(self.inner_is_network_healthy(), NetworkException, "network down")
                ret = self.inner_check_status()
                self.state.pings += 1
                return ret

            def inner_is_network_healthy(self) -> bool:
                return not self.state.network_is_down

            def inner_check_status(self) -> bool:
                return True

        class RealRemote:
            def __init__(self) -> None:
                self.is_down = False

            def is_network_healthy(self) -> bool:
                return not self.is_down

            def ping(self) -> bool:
                if self.is_down:
                    raise NetworkException("network down")
                return True

        class RealApp:
            def __init__(self, remote: Any) -> None:
                self.remote = remote

            def check_status(self) -> bool:
                return self.remote.ping()

        class AppImplPseudoStateMachine(AppStateMachine):
            def __init__(self, state: Optional[AppState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or AppState(), singletons=singletons)

            def inner_is_network_healthy(self) -> bool:
                return sut(RealRemote).is_network_healthy()

            def inner_check_status(self) -> bool:
                return sut(RealApp).check_status()

        fake_remote = synthesize_fake(RemoteStateMachine)()
        real_app = RealApp(fake_remote)
        singletons = {RealApp: real_app, RealRemote: fake_remote}

        app_proto = AppImplPseudoStateMachine(singletons=singletons)
        FuzzCase = compile_hypothesis_test_case(
            proto=app_proto,
            sut_factory=lambda: singletons,
            initial_state_factory=AppState,
            name="AppFuzzTest",
            collaborators=[RemoteStateMachine],
        )

        runner = FuzzCase()
        # Verify target's own seeding transition is suppressed during impl fuzzing
        self.assertIsNone(runner.step_seed_target_down())

        # Collaborator seeding transition is executed
        runner.step_collab_RemoteStateMachine_seed_network_down()
        self.assertTrue(fake_remote.state.is_down)

        # Transition when condition is False verifies SUT raises NetworkException and passes
        runner.step_check_status()

        # Full hypothesis run
        FuzzCase.TestCase().runTest()

    def test_domain_decorator_and_recognizer(self) -> None:
        """Verify @domain method decorator, finite-sequence producers, and harvest clone."""
        from pretense import domain

        class _NumDom:
            @domain(
                valid=lambda self: [1, 42],
                invalid=lambda self: [0, -1],
            )
            def is_positive(self, val: int) -> bool:
                return val > 0

            @domain(valid=lambda self: [2, 4])
            def is_even(self, x: Any) -> bool:
                return isinstance(x, int) and x % 2 == 0

            @domain(valid=lambda self: [4, 6])
            def is_positive_even(self, x: Any) -> bool:
                return self.is_positive(x) and self.is_even(x)

        inst = _NumDom()
        self.assertTrue(inst.is_positive(10))
        self.assertFalse(inst.is_positive(-5))
        self.assertEqual(inst.is_positive.valid_candidates(), (1, 42))
        self.assertEqual(inst.is_positive.invalid_candidates(), (0, -1))

        clone = inst.is_positive.get_harvest_clone()
        self.assertIsNotNone(clone)
        self.assertTrue(clone(10))
        self.assertFalse(clone(-5))

        # Two DomainWrappers sharing module globals must not infinitely recurse.
        _NumDom.is_even.fn.__globals__["_test_other_domain"] = _NumDom.is_positive_even
        _NumDom.is_positive_even.fn.__globals__["_test_even_domain"] = _NumDom.is_even
        try:
            even_clone = inst.is_positive_even.get_harvest_clone()
            self.assertTrue(even_clone(4))
            self.assertFalse(even_clone(3))
        finally:
            _NumDom.is_even.fn.__globals__.pop("_test_other_domain", None)
            _NumDom.is_positive_even.fn.__globals__.pop("_test_even_domain", None)

    def test_edge_buffers_and_intercept_proxy(self) -> None:
        """Verify TemporalBuffer, SpatialBuffer, and InterceptProxy harvest."""
        from pretense.parts.pretense.lib.pretense import (
            TemporalBuffer,
            SpatialBuffer,
            InterceptProxy,
            wrap_proxy,
            unproxy,
        )

        # TemporalBuffer with lookback horizon
        t_buf = TemporalBuffer(lookback_horizon=2)
        t_buf.record("user_1", step_idx=1)
        t_buf.record("user_2", step_idx=2)
        self.assertEqual(set(t_buf.get_candidates(current_step=2)), {"user_1", "user_2"})

        # Step advances past horizon: user_1 expires at step 4 (4 - 1 > 2)
        self.assertEqual(t_buf.get_candidates(current_step=4), ["user_2"])

        # SpatialBuffer with static seeds and freezing
        s_buf = SpatialBuffer(maxlen=5)
        s_buf.add_many([0, 1, 2])
        self.assertEqual(s_buf.get_candidates(), [0, 1, 2])

        # InterceptProxy comparison harvesting
        proxy_val = wrap_proxy(5, s_buf)
        self.assertEqual(unproxy(proxy_val), 5)
        # 5 < 10 intercepts threshold 10 and populates 9, 10, 11
        result = proxy_val < 10
        self.assertTrue(result)
        self.assertIn(10, s_buf.get_candidates())
        self.assertIn(9, s_buf.get_candidates())
        self.assertIn(11, s_buf.get_candidates())

        # Freezing suppresses further additions (e.g. during Hypothesis shrinking)
        s_buf.is_frozen = True
        s_buf.add(999)
        self.assertNotIn(999, s_buf.get_candidates())

        # Attribute access on a composite object must not pollute its SpatialBuffer with scalar field thresholds
        from dataclasses import dataclass

        @dataclass
        class _DummyBox:
            count: int

        box_buf = SpatialBuffer(maxlen=5)
        box_proxy = wrap_proxy(_DummyBox(count=5), box_buf)
        self.assertTrue(box_proxy.count >= 0)
        self.assertEqual(box_buf.get_candidates(), [])

    def test_ast_chained_comparison_normalization(self) -> None:
        """Verify chained comparisons (0 < x < 100) are normalized into conjunctions."""
        import ast
        from pretense.parts.pretense.lib.pretense import _normalize_chained_comparisons

        expr = ast.parse("lambda x: 0 < x < 100", mode="eval").body
        norm = _normalize_chained_comparisons(expr)
        unparsed = ast.unparse(norm)
        self.assertIn("x > 0", unparsed)
        self.assertIn("x < 100", unparsed)
        self.assertIn("and", unparsed)

    def test_flexible_require_arg_forms_and_zero_exceptions(self) -> None:
        """Verify require_arg with types, collections, lambdas, and @domain."""
        import pretense
        from pretense import domain

        # 1. Native type
        pretense.require_arg(42, int)
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg("not_an_int", int)

        # 2. Direct collection/set
        users = {"alice", "bob"}
        pretense.require_arg("alice", users)
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg("eve", users)

        # 3. Unary lambda
        pretense.require_arg(10, lambda x: x > 0)
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg(-5, lambda x: x > 0)

        # 4. @domain method recognizer
        class _VerDom:
            @domain(valid=lambda self: ["v1.0.0", "v2.0.0"])
            def is_valid_ver(self, v: str) -> bool:
                return v.startswith("v")

        ver_dom = _VerDom()
        pretense.require_arg("v2.1.0", ver_dom.is_valid_ver)
        with self.assertRaises(pretense.PretenseSpecificationError):
            pretense.require_arg("invalid", ver_dom.is_valid_ver)

        # 5. Enum native type in require_arg + Hypothesis fuzzing
        from enum import Enum
        from dataclasses import dataclass
        from hypothesis import settings as hyp_settings

        class Mode(Enum):
            FAST = "fast"
            SAFE = "safe"

        class Runner:
            def run(self, mode: Mode) -> str:
                raise NotImplementedError

        @dataclass
        class RunnerState:
            last_mode: Optional[Mode] = None

        class RunnerSM(pretense.StateMachine[RunnerState]):
            def make_initial_state(self) -> RunnerState:
                return RunnerState()

            @pretense.transition(Runner.run)
            def run(self, mode: Mode) -> str:
                pretense.require_arg(mode, Mode)
                ret = self.inner_run(mode)
                self.state.last_mode = mode
                assert ret == mode.value
                return ret

            def inner_run(self, mode: Mode) -> str:
                return mode.value

        enum_fuzz = compile_hypothesis_test_case(
            RunnerSM,
            settings=hyp_settings(max_examples=10, stateful_step_count=4, deadline=None),
            name="EnumRunnerFuzz",
        )
        suite_enum = unittest.defaultTestLoader.loadTestsFromTestCase(enum_fuzz.TestCase)
        res_enum = unittest.TextTestRunner(verbosity=0).run(suite_enum)
        self.assertTrue(res_enum.wasSuccessful())

    def test_terminal_contract_violation_fuzzing(self) -> None:
        from dataclasses import dataclass
        from hypothesis import settings as hyp_settings

        class NegativeAmountError(Exception):
            pass

        class Wallet:
            def deposit(self, amount: int) -> int:
                raise NotImplementedError

        class GoodWallet:
            def deposit(self, amount: int) -> int:
                if amount <= 0:
                    raise NegativeAmountError("must be positive")
                return amount

        class BadWallet:
            def deposit(self, amount: int) -> int:
                # Bug: omits NegativeAmountError check
                return amount

        @dataclass
        class WalletState:
            total: int = 0

        class WalletSM(pretense.StateMachine[WalletState]):
            def make_initial_state(self) -> WalletState:
                return WalletState()

            @pretense.transition(Wallet.deposit)
            def deposit(self, amount: int) -> int:
                pretense.require_arg(
                    amount,
                    lambda x: x > 0,
                    error=NegativeAmountError,
                )
                ret = self.inner_deposit(amount)
                self.state.total += amount
                assert ret == amount
                return ret

            def inner_deposit(self, amount: int) -> int:
                return amount

        # 1. GoodWallet passes terminal contract-violation fuzzing
        good_fuzz = compile_hypothesis_test_case(
            WalletSM,
            sut_factory=GoodWallet,
            settings=hyp_settings(max_examples=15, stateful_step_count=5, deadline=None),
            name="GoodWalletFuzz",
        )
        suite_good = unittest.defaultTestLoader.loadTestsFromTestCase(good_fuzz.TestCase)
        res_good = unittest.TextTestRunner(verbosity=0).run(suite_good)
        self.assertTrue(res_good.wasSuccessful())

        # 2. BadWallet fails terminal contract-violation fuzzing (boundary disagreement)
        bad_fuzz = compile_hypothesis_test_case(
            WalletSM,
            sut_factory=BadWallet,
            settings=hyp_settings(max_examples=30, stateful_step_count=6, deadline=None),
            name="BadWalletFuzz",
        )
        suite_bad = unittest.defaultTestLoader.loadTestsFromTestCase(bad_fuzz.TestCase)
        res_bad = unittest.TextTestRunner(verbosity=0).run(suite_bad)
        self.assertFalse(res_bad.wasSuccessful())

    def test_require_arg_generic_collection_and_domain_initial_edges(self) -> None:
        """Verify typing.Collection[T] works in require_arg and initial_edges seeds without valid=."""
        from collections.abc import Collection
        from hypothesis import settings as hyp_settings
        from pretense.parts.pretense.lib.pretense import (
            PretenseSpecificationError,
            StateMachine,
            domain,
            require_arg,
            transition,
        )

        require_arg(("a", "b"), Collection[str])
        require_arg((), Collection[str])
        with self.assertRaises(PretenseSpecificationError):
            require_arg(-1, Collection[str])
        with self.assertRaises(PretenseSpecificationError):
            require_arg(["a", 1], Collection[str])

        class SeededTarget:
            def accept(self, expr: str) -> str:
                return expr

        class SeededSM(StateMachine[int]):
            def __init__(self, state: int = 0, singletons: Any = None) -> None:
                super().__init__(state=state, singletons=singletons)

            @domain(valid=lambda self: [">=1.0.0", "^2.1.0"])
            def is_seeded_expr(self, val: Any) -> bool:
                return isinstance(val, str) and (val.startswith(">=") or val.startswith("^"))

            @transition(SeededTarget.accept)
            def accept(self, expr: str) -> str:
                require_arg(expr, self.is_seeded_expr)
                return expr

        fuzz_cls = compile_hypothesis_test_case(
            SeededSM,
            settings=hyp_settings(max_examples=10, stateful_step_count=3, deadline=None),
            name="SeededEdgesFuzz",
        )
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(fuzz_cls.TestCase)
        res = unittest.TextTestRunner(verbosity=0).run(suite)
        self.assertTrue(res.wasSuccessful())

        # Dataclass/class domains (e.g. Version) must generate instances via st.from_type
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class _MiniVer:
            major: int
            minor: int

        seen_versions: List[_MiniVer] = []

        class _VerTarget:
            def record(self, v: _MiniVer) -> int:
                return v.major

        class _VerSM(StateMachine[int]):
            def __init__(self, state: int = 0, singletons: Any = None) -> None:
                super().__init__(state=state, singletons=singletons)

            @transition(_VerTarget.record)
            def record(self, v: _MiniVer) -> int:
                require_arg(v, _MiniVer)
                seen_versions.append(v)
                return v.major

        ver_fuzz = compile_hypothesis_test_case(
            _VerSM,
            settings=hyp_settings(max_examples=8, stateful_step_count=3, deadline=None),
            name="DataclassDomainFuzz",
        )
        ver_res = unittest.TextTestRunner(verbosity=0).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(ver_fuzz.TestCase)
        )
        self.assertTrue(ver_res.wasSuccessful())
        self.assertGreater(len(seen_versions), 0)

    def test_rich_harvesting_fields_bool_composition_and_str_int_propagation(self) -> None:
        """Verify field-level harvesting, non-short-circuiting and/or composition, str<->int edges, and EdgeHitAuditor."""
        from dataclasses import dataclass
        import re
        from pretense.parts.pretense.lib.pretense import (
            _ACTIVE_HARVEST_SESSION,
            HarvestSession,
            StateMachine,
            domain,
            wrap_proxy,
        )

        @dataclass(frozen=True)
        class _Pair:
            foo: int
            bar: int

        @domain(valid=lambda _d: [_Pair(foo=5, bar=7)])  # type: ignore[arg-type]
        def is_pos_pair(x: Any) -> bool:
            return isinstance(x, _Pair) and x.foo > 0 and x.bar > 0

        @domain(valid=lambda _d: ["1.2.3"])  # type: ignore[arg-type]
        def is_dotted_ver(s: Any) -> bool:
            return (
                isinstance(s, str)
                and len(s.split(".")) == 3
                and s.split(".")[0].isdigit()
                and int(s.split(".")[0]) >= 0
                and bool(re.compile(r"\d+\.\d+\.\d+").fullmatch(s))
            )

        sm = StateMachine[int](state=0)
        session = HarvestSession(sm._get_spatial_buffer, auditor=sm._edge_auditor)
        tok = _ACTIVE_HARVEST_SESSION.set(session)
        try:
            # Even with foo=0 (LHS False), non-short-circuiting _harvest_and must still harvest x.bar > 0!
            p_proxy = wrap_proxy(_Pair(foo=0, bar=5), sm._get_spatial_buffer(_Pair), session=session)
            self.assertFalse(is_pos_pair.get_harvest_clone()(p_proxy))
            session.compose_bool_edges()

            pair_edges = sm._get_spatial_buffer(_Pair).get_candidates()
            # Single-field perturbations relative to _Pair(0, 5)
            self.assertIn(_Pair(foo=1, bar=5), pair_edges)
            self.assertIn(_Pair(foo=0, bar=0), pair_edges)
            self.assertIn(_Pair(foo=0, bar=1), pair_edges)
            # Composed multi-field corners
            self.assertIn(_Pair(foo=-1, bar=-1), pair_edges)
            self.assertIn(_Pair(foo=1, bar=1), pair_edges)
            # Scalar int buffer also receives -1, 0, 1 without polluting _Pair buffer
            self.assertEqual(set(sm._get_spatial_buffer(int).get_candidates()), {-1, 0, 1})

            # Cross-type str <-> int + split/len/isdigit/regex harvesting
            s_proxy = wrap_proxy("1.2.3", sm._get_spatial_buffer(str), session=session)
            self.assertTrue(is_dotted_ver.get_harvest_clone()(s_proxy))
            str_edges = sm._get_spatial_buffer(str).get_candidates()
            self.assertIn(".", str_edges)
            self.assertIn("1.1.1", str_edges)
            self.assertIn("0", str_edges)
            self.assertIn("1", str_edges)
        finally:
            _ACTIVE_HARVEST_SESSION.reset(tok)

        sm._edge_auditor.record_hit(_Pair, _Pair(foo=1, bar=1))
        report = sm.get_edge_coverage_report()
        self.assertIn(_Pair, report)
        self.assertGreaterEqual(report[_Pair]["hit"], 1)

    def test_stateless_interface_fake_impl_split_and_cross_test(self) -> None:
        """Validate TODO 17 + TODO 18: stateless IfaceSM, stateful FakeSM, ImplSM, and A<->B cross-testing."""
        from dataclasses import dataclass, field
        from hypothesis import settings as hyp_settings
        from pretense import (
            NoMatchingTransitionError,
            StateMachine,
            domain,
            require,
            require_arg,
            sut,
            synthesize_fake,
            transition,
        )

        class RingBufferProto:
            def capacity(self) -> int:
                raise NotImplementedError

            def size(self) -> int:
                raise NotImplementedError

            def push(self, item: int) -> Optional[int]:
                raise NotImplementedError

            def pop(self) -> int:
                raise NotImplementedError

            def clear(self) -> None:
                raise NotImplementedError

            def snapshot_items(self) -> List[int]:
                raise NotImplementedError

        class RingBufferImpl(RingBufferProto):
            def __init__(self, cap: int = 3) -> None:
                self._cap = cap
                self._items: List[int] = []

            def capacity(self) -> int:
                return self._cap

            def size(self) -> int:
                return len(self._items)

            def push(self, item: int) -> Optional[int]:
                evicted: Optional[int] = None
                if len(self._items) >= self._cap:
                    evicted = self._items.pop(0)
                self._items.append(item)
                return evicted

            def pop(self) -> int:
                return self._items.pop(0)

            def clear(self) -> None:
                self._items.clear()

            def snapshot_items(self) -> List[int]:
                return list(self._items)

        class RingBufferIntfA(StateMachine[None]):
            @domain(valid=lambda self: [0, 5, 10, -3], invalid=lambda self: ["bad"])
            def valid_item(self, item: int) -> bool:
                return isinstance(item, int) and not isinstance(item, bool)

            @transition(RingBufferProto.push)
            def push(self, item: int) -> Optional[int]:
                require_arg(item, self.valid_item)
                old_items = self.inner_snapshot_items()
                cap = self.inner_capacity()
                was_full = len(old_items) >= cap
                ret = self.inner_push(item)
                new_items = self.inner_snapshot_items()
                if was_full:
                    assert ret == old_items[0]
                    assert new_items == old_items[1:] + [item]
                else:
                    assert ret is None
                    assert new_items == old_items + [item]
                return ret

            def inner_push(self, item: int) -> Optional[int]:
                raise NotImplementedError

            @transition(RingBufferProto.pop)
            def pop(self) -> int:
                require(self.inner_size() > 0)
                old_items = self.inner_snapshot_items()
                ret = self.inner_pop()
                assert ret == old_items[0]
                assert self.inner_snapshot_items() == old_items[1:]
                return ret

            def inner_pop(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.clear)
            def clear(self) -> None:
                self.inner_clear()
                assert self.inner_size() == 0

            def inner_clear(self) -> None:
                raise NotImplementedError

            @transition(RingBufferProto.capacity)
            def capacity(self) -> int:
                ret = self.inner_capacity()
                assert ret >= 1
                return ret

            def inner_capacity(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.size)
            def size(self) -> int:
                ret = self.inner_size()
                assert 0 <= ret <= self.inner_capacity()
                return ret

            def inner_size(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.snapshot_items)
            def snapshot_items(self) -> List[int]:
                ret = self.inner_snapshot_items()
                assert len(ret) == self.inner_size()
                return ret

            def inner_snapshot_items(self) -> List[int]:
                raise NotImplementedError

        # Independent second interface SM (same contract, different author style)
        class RingBufferIntfB(StateMachine[None]):
            @domain(valid=lambda self: [1, 2, -1, 99], invalid=lambda self: [None])
            def item_dom(self, x: int) -> bool:
                return isinstance(x, int) and not isinstance(x, bool)

            @transition(RingBufferProto.push)
            def push(self, item: int) -> Optional[int]:
                require_arg(item, self.item_dom)
                before = self.inner_snapshot_items()
                cap = self.inner_capacity()
                ret = self.inner_push(item)
                after = self.inner_snapshot_items()
                if len(before) == cap:
                    assert ret == before[0] and after == before[1:] + [item]
                else:
                    assert ret is None and after == before + [item]
                return ret

            def inner_push(self, item: int) -> Optional[int]:
                raise NotImplementedError

            @transition(RingBufferProto.pop)
            def pop(self) -> int:
                require(len(self.inner_snapshot_items()) > 0)
                before = self.inner_snapshot_items()
                ret = self.inner_pop()
                assert ret == before[0]
                assert self.inner_size() == len(before) - 1
                return ret

            def inner_pop(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.clear)
            def clear(self) -> None:
                self.inner_clear()
                assert self.inner_snapshot_items() == []

            def inner_clear(self) -> None:
                raise NotImplementedError

            @transition(RingBufferProto.capacity)
            def capacity(self) -> int:
                ret = self.inner_capacity()
                assert ret > 0
                return ret

            def inner_capacity(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.size)
            def size(self) -> int:
                ret = self.inner_size()
                assert ret == len(self.inner_snapshot_items())
                return ret

            def inner_size(self) -> int:
                raise NotImplementedError

            @transition(RingBufferProto.snapshot_items)
            def snapshot_items(self) -> List[int]:
                ret = self.inner_snapshot_items()
                assert len(ret) <= self.inner_capacity()
                return ret

            def inner_snapshot_items(self) -> List[int]:
                raise NotImplementedError

        @dataclass
        class RingBufferState:
            capacity: int = 3
            items: List[int] = field(default_factory=list)

        class _FakeMixin:
            def _st(self) -> RingBufferState:
                return self.state  # type: ignore[attr-defined]

            def make_initial_state(self) -> RingBufferState:
                return RingBufferState()

            @transition.seeding
            def seed_items(self) -> None:
                self._st().items = [1, 2]

            def inner_capacity(self) -> int:
                return self._st().capacity

            def inner_size(self) -> int:
                return len(self._st().items)

            def inner_push(self, item: int) -> Optional[int]:
                evicted: Optional[int] = None
                if len(self._st().items) >= self._st().capacity:
                    evicted = self._st().items.pop(0)
                self._st().items.append(item)
                return evicted

            def inner_pop(self) -> int:
                return self._st().items.pop(0)

            def inner_clear(self) -> None:
                self._st().items.clear()

            def inner_snapshot_items(self) -> List[int]:
                return list(self._st().items)

        class RingBufferFakeA(_FakeMixin, RingBufferIntfA):
            def __init__(self, state: Optional[RingBufferState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or self.make_initial_state(), singletons=singletons)

        class RingBufferFakeB(_FakeMixin, RingBufferIntfB):
            def __init__(self, state: Optional[RingBufferState] = None, singletons: Any = None) -> None:
                super().__init__(state=state or self.make_initial_state(), singletons=singletons)

        class _ImplMixin:
            def inner_capacity(self) -> int:
                return sut(RingBufferProto).capacity()

            def inner_size(self) -> int:
                return sut(RingBufferProto).size()

            def inner_push(self, item: int) -> Optional[int]:
                return sut(RingBufferProto).push(item)

            def inner_pop(self) -> int:
                return sut(RingBufferProto).pop()

            def inner_clear(self) -> None:
                sut(RingBufferProto).clear()

            def inner_snapshot_items(self) -> List[int]:
                return sut(RingBufferProto).snapshot_items()

        class RingBufferImplA(_ImplMixin, RingBufferIntfA):
            pass

        class RingBufferImplB(_ImplMixin, RingBufferIntfB):
            pass

        # 1. Verify FakeA, FakeB, and cross-swapped FakeA_with_IntfB / FakeB_with_IntfA
        FakeCls = synthesize_fake(RingBufferFakeA, fake_name="FakeRingBuffer")
        self.assertEqual(FakeCls.__name__, "FakeRingBuffer")
        for sm_cls, factory, label in [
            (RingBufferFakeA, None, "FakeA_IntfA"),
            (RingBufferFakeB, None, "FakeB_IntfB"),
            (RingBufferImplA, lambda: RingBufferImpl(3), "Impl_IntfA"),
            (RingBufferImplB, lambda: RingBufferImpl(3), "Impl_IntfB"),
        ]:
            fuzz = compile_hypothesis_test_case(
                sm_cls,
                sut_factory=factory,
                settings=hyp_settings(max_examples=12, stateful_step_count=6, deadline=None),
                name=label,
            )
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(fuzz.TestCase)
            res = unittest.TextTestRunner(verbosity=0).run(suite)
            self.assertTrue(res.wasSuccessful(), f"{label} failed: {res.errors} {res.failures}")

        # 2. Verify forged/narrower @domain validator fails cross-check against valid inputs
        class RingBufferIntfForged(RingBufferIntfA):
            @domain(valid=lambda self: [1, 2])
            def valid_item(self, item: int) -> bool:
                return item in (1, 2)

        class RingBufferImplForged(_ImplMixin, RingBufferIntfForged):
            pass

        sm_forged = RingBufferImplForged(singletons={RingBufferProto: RingBufferImpl(3)})
        with self.assertRaises(NoMatchingTransitionError):
            sm_forged.push(5)  # IntfA accepts 5, forged rejects 5 -> catches divergence!

    def test_lazy_domain_candidate_selection(self) -> None:
        """Verify linear_args validates @domain candidates lazily without scanning every candidate."""
        from pretense import StateMachine, domain, require_arg, transition

        check_calls = 0

        class BoxProto:
            def put(self, x: int) -> int: ...

        class LazySM(StateMachine[Any]):
            @domain(valid=lambda self: list(range(50)))
            def valid_x(self, x: int) -> bool:
                nonlocal check_calls
                check_calls += 1
                return x >= 0

            @transition(BoxProto.put)
            def put(self, x: int) -> int:
                require_arg(x, self.valid_x)
                return x

        sm = LazySM()
        t = sm.transitions[0]
        assert t.args_fn is not None
        parsed = t.args_fn(sm.state, sm)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertGreaterEqual(parsed[0], 0)
        self.assertLess(check_calls, 10)

    def test_nested_test_only_query_skips_redundant_invariants(self) -> None:
        """Verify nested @test_only queries skip redundant check_invariants inside active outer transitions."""
        from unittest import mock
        from pretense import StateMachine, synthesize_fake, test_only, transition

        class RepoProto:
            @test_only
            def items(self) -> list[int]: ...

        class RepoSM(StateMachine[Any]):
            @transition(RepoProto.items)
            def items(self) -> list[int]:
                return [1, 2]

        FakeRepo = synthesize_fake(RepoSM)

        repo_sm = RepoSM()

        class ConsumerProto:
            def read(self) -> list[int]: ...

        class ConsumerSM(StateMachine[Any]):
            @transition(ConsumerProto.read)
            def read(self) -> list[int]:
                return repo_sm.dispatch_transition("items")

        consumer = ConsumerSM()
        with mock.patch.object(
            StateMachine, "check_invariants", autospec=True, wraps=StateMachine.check_invariants
        ) as spy_inv:
            self.assertEqual(consumer.dispatch_transition("read"), [1, 2])
            self.assertEqual(spy_inv.call_count, 1)
            self.assertEqual(repo_sm.dispatch_transition("items"), [1, 2])
            self.assertEqual(spy_inv.call_count, 2)

    def test_synthesize_fake_raises_contracted_error_including_multi_arg(self) -> None:
        """Verify synthesize_fake raises contracted 0-arg and N-arg errors on guard failure."""
        from dataclasses import dataclass
        from pretense import (
            NoMatchingTransitionError,
            StateMachine,
            require,
            require_arg,
            synthesize_fake,
            transition,
        )

        class InvalidAmountError(Exception):
            pass

        class InsufficientFundsError(Exception):
            def __init__(self, amount: int, reason: str) -> None:
                super().__init__(reason)
                self.amount = amount
                self.reason = reason

        class VaultProto:
            def withdraw(self, amount: int) -> int: ...
            def ping(self) -> bool: ...

        @dataclass
        class VaultState:
            balance: int = 10
            active: bool = True

        class VaultSM(StateMachine[VaultState]):
            def make_initial_state(self) -> VaultState:
                return VaultState()

            @transition(VaultProto.withdraw)
            def withdraw(self, amount: int) -> int:
                require(self.state.balance > 0, error=InsufficientFundsError)
                require_arg(amount, lambda x: x > 0, error=InvalidAmountError)
                self.state.balance -= amount
                return self.state.balance

            @transition(VaultProto.ping)
            def ping(self) -> bool:
                require(self.state.active)
                return True

        FakeVault = synthesize_fake(VaultSM)
        fake = FakeVault(VaultState(balance=10, active=False))

        with self.assertRaises(InvalidAmountError):
            fake.withdraw(-5)

        empty_fake = FakeVault(VaultState(balance=0, active=False))
        with self.assertRaises(InsufficientFundsError) as cm:
            empty_fake.withdraw(50)
        self.assertEqual(cm.exception.amount, 50)

        with self.assertRaises(NoMatchingTransitionError):
            empty_fake.ping()

    def test_domain_wrapper_readable_name_in_rejection_reason(self) -> None:
        """Verify DomainWrapper rejection messages show the domain name instead of object repr."""
        from pretense import NoMatchingTransitionError, StateMachine, domain, require_arg, transition

        class BoxProto:
            def put(self, x: int) -> int: ...

        class BoxSM(StateMachine[Any]):
            @domain(valid=lambda self: [1, 2])
            def valid_pos(self, x: int) -> bool:
                return x > 0

            @transition(BoxProto.put)
            def put(self, x: int) -> int:
                require_arg(x, self.valid_pos)
                return x

        sm = BoxSM()
        with self.assertRaises(NoMatchingTransitionError) as cm:
            sm.put(-1)
        msg = str(cm.exception)
        self.assertIn("valid_pos", msg)
        self.assertNotIn("DomainWrapper object at", msg)

    def test_frozen_dataclass_exception_not_masked_by_frozen_instance_error(self) -> None:
        @dataclass(frozen=True)
        class FrozenBoomError(Exception):
            code: str = "boom"

        @dataclass
        class BoomState:
            n: int = 0

        class BoomSM(pretense.StateMachine[BoomState]):
            def make_initial_state(self) -> BoomState:
                return BoomState()

            @pretense.transition()
            def trigger(self) -> None:
                raise FrozenBoomError("boom-detail")

        tc_cls = compile_hypothesis_test_case(BoomSM)
        with self.assertRaises(pretense_impl.PretenseSpecificationError) as cm:
            run_state_machine_as_test(tc_cls)
        self.assertIn("FrozenBoomError", str(cm.exception))

    def test_linear_require_arg_relational_and_valid_lambdas(self) -> None:
        from hypothesis import settings as hyp_settings

        class RangeError(Exception):
            pass

        class KeyErrorCustom(Exception):
            pass

        @dataclass
        class StoreState:
            items: dict[str, int] = field(default_factory=lambda: {"a": 1, "b": 2, "c": 3})

        class StoreSM(pretense.StateMachine[StoreState]):
            def make_initial_state(self) -> StoreState:
                return StoreState()

            @pretense.transition()
            def scan(self, lo: str, hi: str) -> int:
                pretense.valid(lo, lambda: {"a", "b", "c"})
                pretense.valid(hi, lambda: {"a", "b", "c"})
                pretense.require_arg(isinstance(lo, str) and lo in self.state.items, error=KeyErrorCustom)
                pretense.require_arg(isinstance(hi, str) and hi >= lo, error=RangeError)
                ret = self.inner_scan(lo, hi)
                assert ret >= 0
                return ret

            def inner_scan(self, lo: str, hi: str) -> int:
                return sum(1 for k in self.state.items if lo <= k <= hi)

        fuzz_cls = compile_hypothesis_test_case(
            StoreSM,
            settings=hyp_settings(max_examples=15, stateful_step_count=6, deadline=None),
            name="Todo28StoreFuzz",
        )
        run_state_machine_as_test(fuzz_cls)

    def test_when_raised_and_symmetric_violating_exception(self) -> None:
        """Verify symmetric violating(*Exception) and whenRaised(Exc) post-exception assertions."""

        class ServiceBlockedException(Exception):
            pass

        from typing import Protocol

        class LedgerProto(Protocol):
            def count(self) -> int: ...
            def commit(self) -> int: ...

        class LedgerSM(pretense.StateMachine[Any]):
            @pretense.transition(name="count")
            def count(self) -> int:
                return self.inner_count()

            @pretense.transition(LedgerProto.commit)
            def commit(self) -> int:
                pretense.require_env(not self.blocked, ServiceBlockedException)
                before = self.inner_count()
                ret = self.inner_commit()
                assert ret == before + 1
                with pretense.whenRaised(ServiceBlockedException):
                    assert self.inner_count() == before
                return ret

            def inner_count(self) -> int:
                return 0

            def inner_commit(self) -> int:
                return 1

        class CleanImpl:
            def __init__(self) -> None:
                self.n = 0
                self.blocked = False

            def count(self) -> int:
                return self.n

            def commit(self) -> int:
                if self.blocked:
                    raise ServiceBlockedException("blocked")
                self.n += 1
                return self.n

        class CorruptedImpl(CleanImpl):
            def commit(self) -> int:
                if self.blocked:
                    self.n += 1
                    raise ServiceBlockedException("corrupted")
                return super().commit()

        class ImplSM(LedgerSM):
            blocked: bool = False

            def inner_count(self) -> int:
                return pretense.sut(CleanImpl).count()

            def inner_commit(self) -> int:
                return pretense.sut(CleanImpl).commit()

        clean = CleanImpl()
        sm_ok = ImplSM(singletons={CleanImpl: clean, LedgerProto: clean})
        sm_ok.blocked = False
        checked_ok = sm_ok.as_checked(LedgerProto, clean)
        self.assertEqual(checked_ok.commit(), 1)
        clean.blocked = True
        sm_ok.blocked = True
        checked_ok.violating(ServiceBlockedException).commit()
        self.assertEqual(clean.n, 1)

        corrupt = CorruptedImpl()
        corrupt.blocked = True
        sm_bad = ImplSM(singletons={CleanImpl: corrupt, LedgerProto: corrupt})
        sm_bad.blocked = True
        checked_bad = sm_bad.as_checked(LedgerProto, corrupt)
        with self.assertRaises(AssertionError):
            checked_bad.violating(ServiceBlockedException).commit()

    def test_smoke_fake_runs_test_real_against_companion_fake(self) -> None:
        """Verify --smoke-fake skips when Test*Real is absent and binds companion fake when present."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            p_dir = Path(tmp) / "pretense"
            p_dir.mkdir(parents=True, exist_ok=True)
            (p_dir / "counter_pretense.py").write_text(
                "class FakeCounter:\n"
                "    def __init__(self):\n"
                "        self.n = 0\n"
                "    def inc(self) -> int:\n"
                "        self.n += 1\n"
                "        return self.n\n"
                "def make_counter_fake():\n"
                "    return FakeCounter()\n",
                encoding="utf-8",
            )
            impl_no_real = p_dir / "no_real_impl_pretense.py"
            impl_no_real.write_text(
                "class DummyFuzz:\n"
                "    def run_all(self):\n"
                "        pass\n",
                encoding="utf-8",
            )
            self.assertEqual(
                run_pretense_cli([str(impl_no_real), "--smoke-fake"]),
                0,
            )

            impl_with_real = p_dir / "counter_impl_pretense.py"
            impl_with_real.write_text(
                "import unittest\n"
                "class StubImpl:\n"
                "    def inc(self) -> int:\n"
                "        return -999\n"
                "class TestCounterImplReal(unittest.TestCase):\n"
                "    target = StubImpl\n"
                "    def test_inc(self) -> None:\n"
                "        sut = self.target()\n"
                "        self.assertEqual(sut.inc(), 1)\n",
                encoding="utf-8",
            )
            self.assertEqual(
                run_pretense_cli([str(impl_with_real), "--smoke-fake"]),
                0,
            )


if __name__ == "__main__":
    unittest.main()

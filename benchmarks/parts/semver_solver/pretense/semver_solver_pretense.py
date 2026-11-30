"""Pretense interface state machine, fake, and fuzzing for semver_solver."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.semver_solver.lib.semver_solver import (
    InvalidRangeError,
    InvalidVersionError,
    PackageNotFoundError,
    PackageRelease,
    PackageRepository,
    Version,
    VersionEngine,
    VersionRange,
)


class VersionEngineStateMachine(StateMachine[Any]):
    """Stateless interface state machine for VersionEngine."""

    @transition(VersionEngine.parse_version)
    def parse_version(self, text: str) -> Version:
        valid(text, lambda: ("0.0.0", "1.0.0", "1.2.3-alpha.1", "2.1.0+build.5"))
        invalid(text, lambda: ("", "1.2", "01.0.0", "invalid"))
        require_arg("." in text and len(text.split(".")) >= 3 and not text.startswith("01"), error=InvalidVersionError)
        ret = self.inner_parse_version(text)
        assert ret.major >= 0
        return ret

    def inner_parse_version(self, text: str) -> Version:
        ...

    @transition(VersionEngine.parse_range)
    def parse_range(self, text: str) -> VersionRange:
        valid(text, lambda: ("1.0.0", ">=1.0.0 <2.0.0", "^1.2.3", "1.x"))
        invalid(text, lambda: ("", "1.2", "1.0.0, 2.0.0", "1.x-alpha"))
        require_arg(bool(text.strip()) and "," not in text and "1.2" != text and "-alpha" not in text, error=InvalidRangeError)
        ret = self.inner_parse_range(text)
        assert len(ret.raw_text) > 0
        return ret

    def inner_parse_range(self, text: str) -> VersionRange:
        ...


@dataclass
class EngineState:
    parsed: List[str] = field(default_factory=list)


class VersionEngineFakeStateMachine(VersionEngineStateMachine):
    """Stateful in-memory fake for VersionEngine."""

    def make_initial_state(self) -> EngineState:
        return EngineState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.parsed = ["1.0.0"]

    def inner_parse_version(self, text: str) -> Version:
        core = text.split("+", 1)[0].split("-", 1)[0].split(".")
        return Version(major=int(core[0]), minor=int(core[1]), patch=int(core[2]))

    def inner_parse_range(self, text: str) -> VersionRange:
        return VersionRange(raw_text=text)


FakeVersionEngine = synthesize_fake(VersionEngineFakeStateMachine)


def make_semver_engine_fake(state: Optional[EngineState] = None) -> Any:
    return FakeVersionEngine(state=state)


FakeVersionEngineFuzzTest = compile_hypothesis_test_case(
    VersionEngineFakeStateMachine,
    name="FakeVersionEngineFuzzTest",
)

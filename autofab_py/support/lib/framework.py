"""Cleanroom Specification Framework: Structural markers for pure .pyi specifications.

Defines decorator annotations and structural types used in low-level specifications
(`low/<name>.pyi`) and grounding specifications (`grounding/<name>.gt`).

These annotations classify classes into Cleanroom ontological kinds and specify
lifecycle scoping:
- @singleton_type: Active stateful service or coordinator with lifecycle tier scoping.
- @poly_type: Open polymorphic multiton interface or stateless protocol.
- @data_type: Passive immutable value object, record, or sum-type base.
- @variant: Closed sum-type branch extending a @data_type or another @variant.
- @operation: Active callable member with state-transition contracts.
- @override: Specialized implementation or narrowing of a supertype member.
"""

from __future__ import annotations

from typing import Any, Callable, Literal, NoReturn, Optional, TypeVar, Union, overload, override

__all__ = [
    "LifecycleScope",
    "LifecycleTier",
    "singleton_type",
    "poly_type",
    "data_type",
    "variant",
    "operation",
    "override",
    "test_only",
    "QuarantinedBlockReached",
    "unreachable",
]

T = TypeVar("T")
F = TypeVar("F", bound=Callable[..., Any])
LifecycleTier = Literal["system", "agent_session"]


class LifecycleScope:
    """Represents an active lifecycle scope managing singleton instances and cleanup."""

    pass


@overload
def singleton_type(target_cls: type[T], /) -> type[T]: ...


@overload
def singleton_type(
    tier: Optional[LifecycleTier | str] = ...,
    /,
) -> Callable[[type[T]], type[T]]: ...


def singleton_type(
    target_or_tier: Optional[Union[type[T], LifecycleTier, str]] = None,
    /,
) -> Union[type[T], Callable[[type[T]], type[T]]]:
    """Marks an active service or coordinator as a singleton.

    Singletons are stateful services, managers, or coordinators whose lifecycle
    and visibility are bound to a specific tier:
    - "system": Root system tier; singletons persist across the entire application.
    - "agent_session" (or custom subordinate tiers): Scoped to an active session phase.

    Subordinate services express their tier membership statically by inheriting
    `InTier[TierType]` (imported from `support.lib.lifecycle`).

    Can be used with or without arguments:
        @singleton_type
        class MyService(InTier[SystemTier]): ...

        @singleton_type("system")
        class MyService(InTier[SystemTier]): ...

    Initialization and lifecycle contracts:
    - Module registration: Implementation modules register singletons via auto-generated
      module-level `__initialize__(registry=None) -> None`. Classes NEVER define `__initialize__`.
    - Instance initialization: Singletons initialize their private backing state in
      standard `__init__(self) -> None` or the inherited lifecycle post-instantiation hook
      `def initialize(self) -> None:`.
    """
    if isinstance(target_or_tier, type):
        return target_or_tier

    def decorator(cls: type[T]) -> type[T]:
        return cls

    return decorator


def poly_type(cls: type[T]) -> type[T]:
    """Marks an open polymorphic interface or abstract protocol.

    Poly types represent purely abstract open capabilities or protocols that can have
    multiple dynamic implementations. Rules:
    - @poly_type is purely abstract: it cannot be refined by a poly_type with the same short name,
      but it can be extended by other poly types to create new abstract object types.
    - Only singletons (@singleton_type) and data types (@data_type, @variant) can be instantiated
      in production code.
    - In unit tests, poly types may be instantiated only to test singletons that require
      instances of poly types to be tested with (e.g. as mock or stub collaborators).
    - An _impl component with no singletons has nothing to test.
    """
    return cls


def data_type(cls: type[T]) -> type[T]:
    """Marks a passive structural value type with value equality.

    Data types represent records, value objects, immutable domain entities,
    and messages. They:
    - Declare fields directly as typed dataclass attributes.
    - Never inherit from active singleton services.
    - May serve as the base root of a closed sum-type hierarchy for @variant types.
    """
    return cls


def variant(cls: type[T]) -> type[T]:
    """Marks a closed sum-type variant extending a base @data_type or another @variant.

    Variants represent discriminated alternative cases of a sum type (e.g., Success vs Failure,
    or different message types). A variant must always inherit from a @data_type or another
    @variant, never from an active service.
    """
    return cls


def operation(func: F) -> F:
    """Marks a member as an active callable operation on a service or data type.

    In @singleton_type and @poly_type classes, every member method is either an @operation
    (performing an action or state transition) or a @property (exposing state or references).
    Operations define preconditions (PRECONDITIONS:) and postconditions (POSTCONDITIONS:).
    """
    return func


def test_only(func: F) -> F:
    """Marks a member as a non-mutating test-only observability query."""
    setattr(func, "__test_only__", True)
    return func


class QuarantinedBlockReached(AssertionError):
    """Raised when a coverage-quarantined unreachable() block executes at runtime."""


class _Unreachable:
    """Marks unreachable code blocks and branches.

    Supports both context manager syntax:
        with unreachable:
            ...
        with unreachable("reason"):
            ...
    and call syntax:
        unreachable()
        unreachable("reason")
    """

    def __call__(self, reason: str = "Unreachable code executed") -> NoReturn:
        raise QuarantinedBlockReached(f"Unreachable: {reason}")

    def __enter__(self) -> None:
        raise QuarantinedBlockReached("Unreachable: block reached")

    def __exit__(self, *args: Any) -> None:
        pass


unreachable = _Unreachable()

"""Interface protocol and data types for saga_coord."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol, Sequence, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

SagaId = NewType("SagaId", str)
PlanId = NewType("PlanId", str)
StepId = NewType("StepId", str)
IdempotencyKey = NewType("IdempotencyKey", str)


class SagaStatus(Enum):
    """Lifecycle status of a saga instance."""

    QUEUED = "queued"
    PENDING = "pending"
    RUNNING = "running"
    COMPENSATING = "compensating"
    COMPLETED = "completed"
    COMPENSATED = "compensated"
    FAILED = "failed"


class StepKind(Enum):
    """Forward action kind executed by a saga step."""

    HOLD_FUNDS = "hold_funds"
    CAPTURE_FUNDS = "capture_funds"
    RESERVE_STOCK = "reserve_stock"
    RENEW_LEASE = "renew_lease"
    COMMIT_STOCK = "commit_stock"
    NOOP = "noop"


class CompensationKind(Enum):
    """Compensating action kind executed on rollback."""

    RELEASE_HOLD = "release_hold"
    REFUND_HOLD = "refund_hold"
    RELEASE_STOCK = "release_stock"
    NONE = "none"


class StepRole(Enum):
    """Transactional role of a step relative to the saga's pivot boundary."""

    COMPENSATABLE = "compensatable"
    PIVOT = "pivot"
    RETRIABLE = "retriable"


class IsolationLevel(Enum):
    """Concurrency isolation level controlling exclusive resource locking."""

    READ_COMMITTED = "read_committed"
    SERIALIZABLE = "serializable"


@data_type
@dataclass(frozen=True)
class SagaStepDef:
    """Definition of a single step node in a saga DAG plan."""

    step_id: StepId
    depends_on: Tuple[StepId, ...]
    action: StepKind
    compensation: CompensationKind
    target_step: Optional[StepId] = None
    role: StepRole = StepRole.COMPENSATABLE


@data_type
@dataclass(frozen=True)
class SagaPlan:
    """Validated DAG template for saga execution."""

    plan_id: PlanId
    steps: Tuple[SagaStepDef, ...]
    max_compensation_retries: int = 1


@data_type
@dataclass(frozen=True)
class StepResourceOverride:
    """Per-step resource binding overriding the default saga payload."""

    step_id: StepId
    account_id: str
    currency: str
    amount: int
    sku: str
    quantity: int


@data_type
@dataclass(frozen=True)
class SagaPayload:
    """Domain payload supplying account, currency, amount, SKU, quantity, lease TTL, and optional per-step overrides."""

    account_id: str
    currency: str
    amount: int
    sku: str
    quantity: int
    ttl_ticks: int
    step_overrides: Tuple[StepResourceOverride, ...] = ()


@data_type
@dataclass(frozen=True)
class SagaBatchItem:
    """Single saga submission item inside an atomic batch."""

    saga_id: SagaId
    plan_id: PlanId
    idempotency_key: IdempotencyKey
    payload: SagaPayload
    priority: int = 0
    depends_on_sagas: Tuple[SagaId, ...] = ()
    isolation: IsolationLevel = IsolationLevel.READ_COMMITTED
    deadline_tick: Optional[int] = None


@data_type
class SagaCoordError(PretenseSpecificationError):
    """Base contract error for saga coordinator operations."""


@data_type
class DuplicatePlanError(SagaCoordError):
    """Raised when registering a plan_id that is already registered."""


@data_type
class InvalidPlanError(SagaCoordError):
    """Raised when a saga plan violates DAG, dependency, retry, pivot, or compensation rules."""


@data_type
class UnknownPlanError(SagaCoordError):
    """Raised when referencing an unregistered plan_id."""


@data_type
class DuplicateSagaError(SagaCoordError):
    """Raised when starting a saga_id already bound to a different idempotency_key."""


@data_type
class IdempotencyConflictError(SagaCoordError):
    """Raised when an idempotency_key is reused with a different saga_id, plan_id, or payload."""


@data_type
class UnknownSagaError(SagaCoordError):
    """Raised when referencing an unregistered saga_id."""


@data_type
class InvalidPayloadError(SagaCoordError):
    """Raised when a saga payload, override, or extra_retries parameter is invalid."""


@data_type
class InvalidBatchError(SagaCoordError):
    """Raised when a saga batch is empty or contains duplicate saga_id or idempotency_key entries."""


@data_type
class QuotaExceededError(SagaCoordError):
    """Raised when starting a saga or batch would exceed max_per_account_sagas."""


@data_type
class SagaQueuedError(SagaCoordError):
    """Raised when stepping or running a saga that is still queued awaiting admission."""


@data_type
class InvalidSagaStateError(SagaCoordError):
    """Raised when requeuing a non-failed saga or configuring non-positive limits."""


@data_type
class PivotReachedError(SagaCoordError):
    """Raised when aborting or requeuing a saga that has already completed its pivot step."""


@data_type
class InvalidSagaDependencyError(SagaCoordError):
    """Raised when cross-saga dependencies are unknown, self-referential, cyclic, or already failed or compensated."""


@data_type
class InvalidTickError(SagaCoordError):
    """Raised when advancing logical time by a non-positive delta or setting a deadline not after current_tick."""


@data_type
class SagaTerminalError(SagaCoordError):
    """Raised when stepping, running, or aborting a saga that is already in a terminal state."""


@data_type
class CoordinatorIOException(Exception):
    """Operational exception raised when an unrecoverable persistence or service I/O failure occurs."""


@poly_type
class SagaCoordinator(InTier[SystemTier]):
    """Distributed saga coordinator in the system tier."""

    @operation
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        ...

    @operation
    def register_saga_plan(self, plan: SagaPlan) -> None:
        """Register and validate a multi-step saga DAG plan."""
        ...

    @operation
    def start_saga(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int = 0,
        depends_on_sagas: Tuple[SagaId, ...] = (),
        isolation: IsolationLevel = IsolationLevel.READ_COMMITTED,
        deadline_tick: Optional[int] = None,
    ) -> SagaStatus:
        """Start a saga instance idempotently, admitting or queuing based on capacity, dependencies, and resource locks."""
        ...

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        ...

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward waves and any required compensations or post-pivot retries until terminal."""
        ...

    @operation
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        ...

    @operation
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        ...

    @operation
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        """Advance the logical clock and expire sagas whose deadlines or uncommitted lease TTLs elapsed."""
        ...

    @operation
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status."""
        ...

    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure."""
        ...

    @test_only
    @operation
    def saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        ...

    @test_only
    @operation
    def completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        ...

    @test_only
    @operation
    def compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        ...

    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        ...

    @test_only
    @operation
    def queued_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        ...

    @test_only
    @operation
    def plan_exists(self, plan_id: PlanId) -> bool:
        """Return True when plan_id is registered."""
        ...

    @test_only
    @operation
    def current_tick(self) -> int:
        """Return current logical clock tick."""
        ...

    @test_only
    @operation
    def locked_resources(self) -> Tuple[str, ...]:
        """Return sorted tuple of resource keys currently locked by admitted SERIALIZABLE sagas."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

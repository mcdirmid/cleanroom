"""Low-level interface specification for saga_coord."""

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
    """Definition of a single step node in a saga DAG plan.

    Args:
        step_id: Unique step identifier within the plan.
        depends_on: Prerequisite step identifiers that must complete before this step.
        action: Forward action kind for this step.
        compensation: Compensating action kind if rollback occurs after this step completes.
        target_step: Prerequisite step identifier whose created resource this step captures, renews, or commits, or None.
        role: Transactional role relative to the saga pivot boundary.
    """

    step_id: StepId
    depends_on: Tuple[StepId, ...]
    action: StepKind
    compensation: CompensationKind
    target_step: Optional[StepId] = None
    role: StepRole = StepRole.COMPENSATABLE


@data_type
@dataclass(frozen=True)
class SagaPlan:
    """Validated DAG template for saga execution.

    Args:
        plan_id: Unique plan identifier.
        steps: Non-empty sequence of step definitions forming a DAG.
        max_compensation_retries: Non-negative maximum retry attempts per compensating or retriable step on transient faults.
    """

    plan_id: PlanId
    steps: Tuple[SagaStepDef, ...]
    max_compensation_retries: int = 1


@data_type
@dataclass(frozen=True)
class StepResourceOverride:
    """Per-step resource binding overriding the default saga payload.

    Args:
        step_id: Target step identifier within the saga plan.
        account_id: Non-empty customer account identifier.
        currency: Non-empty currency code.
        amount: Positive monetary amount.
        sku: Non-empty SKU identifier.
        quantity: Positive stock quantity.
    """

    step_id: StepId
    account_id: str
    currency: str
    amount: int
    sku: str
    quantity: int


@data_type
@dataclass(frozen=True)
class SagaPayload:
    """Domain payload supplying account, currency, amount, SKU, quantity, lease TTL, and optional per-step overrides.

    Args:
        account_id: Non-empty customer account identifier.
        currency: Non-empty currency code.
        amount: Positive monetary amount.
        sku: Non-empty SKU identifier.
        quantity: Positive stock quantity.
        ttl_ticks: Positive reservation lease duration in ticks.
        step_overrides: Optional per-step resource bindings.
    """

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
    """Single saga submission item inside an atomic batch.

    Args:
        saga_id: Unique saga identifier.
        plan_id: Registered saga plan identifier.
        idempotency_key: Unique idempotency key for deduplication.
        payload: Domain payload for saga execution.
        priority: Admission priority (higher integer admits earlier).
        depends_on_sagas: Upstream saga identifiers that must complete before this saga is admitted.
        isolation: Concurrency isolation level for resource locking.
        deadline_tick: Optional logical clock tick at which the saga expires if non-terminal.
    """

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
        """Configure coordinator admission and per-account concurrency limits.

        PRECONDITIONS:
            - [slug:saga_coord.configure_limits.invalid]: WHEN max_active_sagas <= 0 or max_per_account_sagas <= 0, MUST raise InvalidSagaStateError.

        POSTCONDITIONS:
            - [slug:saga_coord.configure_limits.configured]: MUST update active and per-account limits and admit eligible queued sagas in conflict-aware priority order up to max_active_sagas.
        """
        ...

    @operation
    def register_saga_plan(self, plan: SagaPlan) -> None:
        """Register and validate a multi-step saga DAG plan.

        PRECONDITIONS:
            - [slug:saga_coord.register_saga_plan.duplicate_plan]: WHEN self.plan_exists(plan.plan_id), MUST raise DuplicatePlanError.
            - [slug:saga_coord.register_saga_plan.empty_or_negative_retries]: WHEN len(plan.steps) == 0 or plan.max_compensation_retries < 0, MUST raise InvalidPlanError.
            - [slug:saga_coord.register_saga_plan.invalid_dag_or_pairing]: WHEN plan contains duplicate step_id, unknown depends_on, cyclic dependencies, invalid step role ordering (multiple pivots on a path, compensatable step after pivot/retriable, or non-NONE compensation on pivot/retriable), or invalid action/compensation/target_step pairing, MUST raise InvalidPlanError.

        POSTCONDITIONS:
            - [slug:saga_coord.register_saga_plan.registered]: MUST store the validated plan so self.plan_exists(plan.plan_id) is True.
        """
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
        """Start a saga instance idempotently, admitting or queuing based on capacity, dependencies, and resource locks.

        PRECONDITIONS:
            - [slug:saga_coord.start_saga.unknown_plan]: WHEN not self.plan_exists(plan_id), MUST raise UnknownPlanError.
            - [slug:saga_coord.start_saga.invalid_payload]: WHEN payload or any step_override has empty identifiers, non-positive numeric fields, or duplicate override step_ids, MUST raise InvalidPayloadError.
            - [slug:saga_coord.start_saga.idempotency_conflict]: WHEN idempotency_key was previously bound to a different saga_id, plan_id, or payload, MUST raise IdempotencyConflictError.
            - [slug:saga_coord.start_saga.duplicate_saga]: WHEN saga_id already exists with a different idempotency_key, MUST raise DuplicateSagaError.
            - [slug:saga_coord.start_saga.invalid_dependency]: WHEN any dep in depends_on_sagas is unknown, equals saga_id, or is in COMPENSATED or FAILED status, MUST raise InvalidSagaDependencyError.
            - [slug:saga_coord.start_saga.invalid_deadline]: WHEN deadline_tick is not None and deadline_tick <= self.current_tick(), MUST raise InvalidTickError.
            - [slug:saga_coord.start_saga.quota_exceeded]: WHEN starting the saga would exceed max_per_account_sagas for payload.account_id, MUST raise QuotaExceededError.

        POSTCONDITIONS:
            - [slug:saga_coord.start_saga.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException leaving coordinator state unchanged.
            - [slug:saga_coord.start_saga.idempotent]: WHEN idempotency_key matches an existing saga with identical plan_id and payload, MUST return its current SagaStatus without creating a duplicate.
            - [slug:saga_coord.start_saga.started]: MUST create the saga in PENDING status when active capacity, completed dependencies, and resource locks permit (locking resources if SERIALIZABLE), or QUEUED status otherwise, returning that status.
        """
        ...

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step.

        PRECONDITIONS:
            - [slug:saga_coord.step_saga.unknown_saga]: WHEN self.saga_status(saga_id) is None, MUST raise UnknownSagaError.
            - [slug:saga_coord.step_saga.queued]: WHEN self.saga_status(saga_id) == SagaStatus.QUEUED, MUST raise SagaQueuedError.
            - [slug:saga_coord.step_saga.terminal]: WHEN self.saga_status(saga_id) in (SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED), MUST raise SagaTerminalError.

        POSTCONDITIONS:
            - [slug:saga_coord.step_saga.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException.
            - [slug:saga_coord.step_saga.stepped]: MUST execute all ready forward steps in the current wave in lexicographical order (halting on first failure, compensating pre-pivot failures, or retrying post-pivot retriable steps up to max_compensation_retries before failing) or execute the next compensation step (omitting release compensations superseded by completed captures/commits), release any held locks and cascade-abort downstream dependents on COMPENSATED/FAILED, admit eligible queued sagas on terminal transition, and return the updated SagaStatus.
        """
        ...

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward waves and any required compensations or post-pivot retries until terminal.

        PRECONDITIONS:
            - [slug:saga_coord.run_to_completion.unknown_saga]: WHEN self.saga_status(saga_id) is None, MUST raise UnknownSagaError.
            - [slug:saga_coord.run_to_completion.queued]: WHEN self.saga_status(saga_id) == SagaStatus.QUEUED, MUST raise SagaQueuedError.
            - [slug:saga_coord.run_to_completion.terminal]: WHEN self.saga_status(saga_id) in (SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED), MUST raise SagaTerminalError.

        POSTCONDITIONS:
            - [slug:saga_coord.run_to_completion.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException.
            - [slug:saga_coord.run_to_completion.completed]: MUST drive the saga to SagaStatus.COMPLETED, SagaStatus.COMPENSATED, or SagaStatus.FAILED, release locks, cascade-abort downstream dependents on COMPENSATED/FAILED, admit eligible queued sagas on terminal transition, and return that terminal status.
        """
        ...

    @operation
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation.

        PRECONDITIONS:
            - [slug:saga_coord.abort_saga.unknown_saga]: WHEN self.saga_status(saga_id) is None, MUST raise UnknownSagaError.
            - [slug:saga_coord.abort_saga.terminal]: WHEN self.saga_status(saga_id) in (SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED), MUST raise SagaTerminalError.
            - [slug:saga_coord.abort_saga.pivot_reached]: WHEN the saga has already completed a pivot step, MUST raise PivotReachedError.

        POSTCONDITIONS:
            - [slug:saga_coord.abort_saga.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException.
            - [slug:saga_coord.abort_saga.aborted]: MUST transition a QUEUED saga directly to COMPENSATED or transition an active saga to COMPENSATING (or COMPENSATED if no compensable steps exist), cascade-abort downstream dependents, admit eligible queued sagas when capacity and locks open, and return the updated SagaStatus.
        """
        ...

    @operation
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries.

        PRECONDITIONS:
            - [slug:saga_coord.requeue_failed_saga.invalid_retries]: WHEN extra_retries <= 0, MUST raise InvalidPayloadError.
            - [slug:saga_coord.requeue_failed_saga.unknown_saga]: WHEN self.saga_status(saga_id) is None, MUST raise UnknownSagaError.
            - [slug:saga_coord.requeue_failed_saga.invalid_state]: WHEN self.saga_status(saga_id) != SagaStatus.FAILED, MUST raise InvalidSagaStateError.
            - [slug:saga_coord.requeue_failed_saga.pivot_reached]: WHEN the saga has already completed a pivot step, MUST raise PivotReachedError.

        POSTCONDITIONS:
            - [slug:saga_coord.requeue_failed_saga.requeued]: MUST grant extra_retries to remaining uncompensated steps and transition to COMPENSATING (or COMPENSATED if none remain).
        """
        ...

    @operation
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        """Advance the logical clock and expire sagas whose deadlines or uncommitted lease TTLs elapsed.

        PRECONDITIONS:
            - [slug:saga_coord.advance_tick.invalid_ticks]: WHEN ticks <= 0, MUST raise InvalidTickError.

        POSTCONDITIONS:
            - [slug:saga_coord.advance_tick.advanced]: MUST advance current_tick() by ticks, decrement active uncommitted reservation lease TTLs, auto-abort pre-pivot sagas (or seal post-pivot sagas FAILED) whose deadline or uncommitted lease expired, cascade-abort downstream dependents, admit eligible queued sagas, and return expired SagaIds in ascending order.
        """
        ...

    @operation
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status.

        PRECONDITIONS:
            - [slug:saga_coord.recover_saga.unknown_saga]: WHEN self.saga_status(saga_id) is None, MUST raise UnknownSagaError.

        POSTCONDITIONS:
            - [slug:saga_coord.recover_saga.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException.
            - [slug:saga_coord.recover_saga.recovered]: MUST reconcile recorded history (sealing FAILED if compensation already failed without a terminal seal, and extending active uncommitted leases with up to max_compensation_retries retries on transient operational timeouts before resuming forward execution), admit eligible queued sagas on terminal transition, and return the consistent SagaStatus.
        """
        ...

    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure.

        PRECONDITIONS:
            - [slug:saga_coord.submit_saga_batch.invalid_batch]: WHEN len(requests) == 0 or requests contain duplicate saga_id or idempotency_key, MUST raise InvalidBatchError.
            - [slug:saga_coord.submit_saga_batch.unknown_plan]: WHEN any item references an unregistered plan_id, MUST raise UnknownPlanError.
            - [slug:saga_coord.submit_saga_batch.invalid_payload]: WHEN any item payload or step_override is invalid, MUST raise InvalidPayloadError.
            - [slug:saga_coord.submit_saga_batch.conflict]: WHEN any item conflicts with an existing idempotency_key or saga_id, MUST raise IdempotencyConflictError or DuplicateSagaError.
            - [slug:saga_coord.submit_saga_batch.invalid_dependency]: WHEN any item dependency is unknown, failed or compensated, or forms a cycle across existing and batch sagas, MUST raise InvalidSagaDependencyError.
            - [slug:saga_coord.submit_saga_batch.invalid_deadline]: WHEN any item has deadline_tick is not None and deadline_tick <= self.current_tick(), MUST raise InvalidTickError.
            - [slug:saga_coord.submit_saga_batch.quota_exceeded]: WHEN aggregate per-account active sagas across the batch would exceed max_per_account_sagas, MUST raise QuotaExceededError.

        POSTCONDITIONS:
            - [slug:saga_coord.submit_saga_batch.io_error]: WHEN unrecoverable persistence failure occurs, MUST raise CoordinatorIOException leaving all coordinator state unchanged.
            - [slug:saga_coord.submit_saga_batch.submitted]: MUST start all items atomically (respecting admission limits, dependencies, resource locks, and priorities) and return a tuple of SagaStatus values in request order.
        """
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
# SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_212857_deepseek-flash_saga_coord_baseline
# Timestamp: 2026-11-19T21:28:57.258360+00:00
# Benchmark Task: saga_coord
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 67,244
#   Cached Inbound Tokens:   5,007,744
#   Outbound Tokens:         105,531
#   Total Tokens:            5,180,519
#   Financial Cost ($USD):   $0.0884
#   Wall Clock Duration:     516.50s
#   Step Latencies (s):      [499.2]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       57
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: audit_journal.py ===
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Protocol, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import Singleton, SystemTier

EventId = NewType("EventId", str)


class JournalEventKind(Enum):
    """Kind of event recorded in the saga audit journal."""

    SAGA_STARTED = "saga_started"
    STEP_COMPLETED = "step_completed"
    STEP_FAILED = "step_failed"
    STEP_COMPENSATED = "step_compensated"
    SAGA_TERMINATED = "saga_terminated"


@data_type
@dataclass(frozen=True)
class JournalEvent:
    """Immutable append-only audit journal entry."""

    event_id: EventId
    saga_id: str
    seq: int
    kind: JournalEventKind
    step_id: str
    detail: str


@data_type
class AuditJournalError(PretenseSpecificationError):
    """Base contract error for audit journal operations."""


@data_type
class TerminalSagaError(AuditJournalError):
    """Raised when appending a new event to an already-terminal saga."""


@data_type
class JournalIOException(Exception):
    """Operational exception raised when journal storage I/O fails."""


@poly_type
class AuditJournal(Singleton[SystemTier], Protocol):
    """Append-only idempotent saga event log in the system tier."""

    @operation
    def append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        """Append an event to a saga's journal idempotently."""
        ...

    @operation
    def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        """Read all recorded events for saga_id in ascending sequence order."""
        ...

    @operation
    def mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        """Seal saga_id as terminal idempotently."""
        ...

    @test_only
    @operation
    def event_count(self, saga_id: str) -> int:
        """Return number of events recorded for saga_id."""
        ...

    @test_only
    @operation
    def is_terminal(self, saga_id: str) -> bool:
        """Return True when saga_id has been sealed terminal."""
        ...

    @test_only
    @operation
    def event_exists(self, saga_id: str, event_id: EventId) -> bool:
        """Return True when event_id has been recorded for saga_id."""
        ...

    @test_only
    @operation
    def is_writable(self) -> bool:
        """Return True when journal storage is writable."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import Singleton, SystemTier

SkuId = NewType("SkuId", str)
LeaseId = NewType("LeaseId", str)


class LeaseStatus(Enum):
    """Lifecycle status of a SKU reservation lease."""

    RESERVED = "reserved"
    COMMITTED = "committed"
    RELEASED = "released"
    EXPIRED = "expired"


@data_type
@dataclass(frozen=True)
class LeaseRecord:
    """Immutable record describing a SKU reservation lease."""

    lease_id: LeaseId
    sku: SkuId
    quantity: int
    ttl_ticks: int
    status: LeaseStatus


@data_type
class InventoryLockError(PretenseSpecificationError):
    """Base contract error for inventory lock operations."""


@data_type
class InvalidQuantityError(InventoryLockError):
    """Raised when quantity, ttl_ticks, or extra_ticks is not positive."""


@data_type
class DuplicateLeaseError(InventoryLockError):
    """Raised when reserving with an already-registered lease_id."""


@data_type
class OutOfStockError(InventoryLockError):
    """Raised when available stock for sku is below the requested quantity."""


@data_type
class UnknownLeaseError(InventoryLockError):
    """Raised when referencing an unregistered lease_id."""


@data_type
class LeaseExpiredError(InventoryLockError):
    """Raised when operating on an expired lease."""


@data_type
class InvalidLeaseStateError(InventoryLockError):
    """Raised when a lease transition is incompatible with its current status."""


@data_type
class LockTimeoutException(Exception):
    """Operational exception raised when sharded lock acquisition times out."""


@poly_type
class InventoryLock(Singleton[SystemTier], Protocol):
    """Sharded SKU reservation service in the system tier."""

    @operation
    def reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        """Reserve SKU stock under a time-bounded lease."""
        ...

    @operation
    def commit(self, lease_id: LeaseId) -> LeaseRecord:
        """Commit a reserved SKU lease."""
        ...

    @operation
    def release(self, lease_id: LeaseId) -> LeaseRecord:
        """Release a reserved SKU lease back to available stock."""
        ...

    @operation
    def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        """Extend the TTL of a reserved SKU lease."""
        ...

    @test_only
    @operation
    def available_stock(self, sku: SkuId) -> int:
        """Return available stock units for sku."""
        ...

    @test_only
    @operation
    def lease_exists(self, lease_id: LeaseId) -> bool:
        """Return True when lease_id is registered."""
        ...

    @test_only
    @operation
    def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        """Return current LeaseStatus for lease_id, or None when unknown."""
        ...

    @test_only
    @operation
    def lease_quantity(self, lease_id: LeaseId) -> int:
        """Return reserved quantity for lease_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def lease_ttl(self, lease_id: LeaseId) -> int:
        """Return remaining ttl_ticks for lease_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def is_healthy(self) -> bool:
        """Return True when sharded lock acquisition is healthy."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import Singleton, SystemTier

AccountId = NewType("AccountId", str)
CurrencyCode = NewType("CurrencyCode", str)
HoldId = NewType("HoldId", str)


class HoldStatus(Enum):
    """Lifecycle status of an escrow hold."""

    HELD = "held"
    CAPTURED = "captured"
    RELEASED = "released"
    REFUNDED = "refunded"
    EXPIRED = "expired"


@data_type
@dataclass(frozen=True)
class HoldRecord:
    """Immutable record describing an escrow hold."""

    hold_id: HoldId
    account_id: AccountId
    currency: CurrencyCode
    amount: int
    status: HoldStatus


@data_type
class LedgerVaultError(PretenseSpecificationError):
    """Base contract error for ledger vault operations."""


@data_type
class InvalidAmountError(LedgerVaultError):
    """Raised when a hold amount is not positive."""


@data_type
class DuplicateHoldError(LedgerVaultError):
    """Raised when placing a hold with an already-registered hold_id."""


@data_type
class InsufficientFundsError(LedgerVaultError):
    """Raised when available balance is insufficient for the requested hold."""


@data_type
class UnknownHoldError(LedgerVaultError):
    """Raised when referencing an unregistered hold_id."""


@data_type
class HoldExpiredError(LedgerVaultError):
    """Raised when operating on an expired hold."""


@data_type
class InvalidHoldStateError(LedgerVaultError):
    """Raised when a hold transition is incompatible with its current status."""


@data_type
class VaultUnavailableException(Exception):
    """Operational exception raised when the escrow backend is unavailable."""


@poly_type
class LedgerVault(Singleton[SystemTier], Protocol):
    """Multi-currency escrow service in the system tier."""

    @operation
    def hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        """Place an escrow hold on an account's currency balance."""
        ...

    @operation
    def capture(self, hold_id: HoldId) -> HoldRecord:
        """Capture a held escrow."""
        ...

    @operation
    def release(self, hold_id: HoldId) -> HoldRecord:
        """Release a held escrow back to available balance."""
        ...

    @operation
    def refund(self, hold_id: HoldId) -> HoldRecord:
        """Refund a captured escrow back to available balance."""
        ...

    @test_only
    @operation
    def available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
        """Return available balance for account_id and currency."""
        ...

    @test_only
    @operation
    def hold_exists(self, hold_id: HoldId) -> bool:
        """Return True when hold_id is registered."""
        ...

    @test_only
    @operation
    def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        """Return current HoldStatus for hold_id, or None when unknown."""
        ...

    @test_only
    @operation
    def held_amount(self, hold_id: HoldId) -> int:
        """Return held amount for hold_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def is_available(self) -> bool:
        """Return True when the ledger vault backend is available."""
        ...

    @test_only
    @operation
    def total_holds(self) -> int:
        """Return total number of registered holds."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, NewType, Optional, Sequence, Set, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import Singleton, SystemTier, get_singleton

from . import audit_journal, inventory_lock, ledger_vault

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
    """Transactional role of a step relative to the saga pivot boundary."""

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


_TERMINAL_STATUSES = (SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED)
_ACTIVE_STATUSES = (SagaStatus.PENDING, SagaStatus.RUNNING, SagaStatus.COMPENSATING)


class _SagaState:
    """Mutable coordinator bookkeeping for one saga instance."""

    def __init__(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
        submission_seq: int,
    ) -> None:
        self.saga_id = saga_id
        self.plan_id = plan_id
        self.idempotency_key = idempotency_key
        self.payload = payload
        self.priority = priority
        self.depends_on = depends_on
        self.isolation = isolation
        self.deadline_tick = deadline_tick
        self.submission_seq = submission_seq
        self.status = SagaStatus.QUEUED
        self.completed: List[StepId] = []
        self.compensated: List[StepId] = []
        self.failed_steps: List[StepId] = []
        self.event_seq = 0
        self.journal_epoch = 0
        self.compensation_budget = 0
        self.locked: Tuple[str, ...] = ()
        self.holds: Dict[StepId, ledger_vault.HoldId] = {}
        self.leases: Dict[StepId, Tuple[inventory_lock.LeaseId, int]] = {}


@poly_type
class SagaCoordinator(Singleton[SystemTier]):
    """Distributed saga coordinator in the system tier."""

    def __init__(self) -> None:
        self._plans: Dict[PlanId, SagaPlan] = {}
        self._sagas: Dict[SagaId, _SagaState] = {}
        self._idempotency: Dict[IdempotencyKey, SagaId] = {}
        self._max_active = 10
        self._max_per_account = 10
        self._tick = 0
        self._submission_counter = 0

    @operation
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        if max_active_sagas <= 0 or max_per_account_sagas <= 0:
            raise InvalidSagaStateError()
        self._max_active = max_active_sagas
        self._max_per_account = max_per_account_sagas
        self._admit_queued()

    @operation
    def register_saga_plan(self, plan: SagaPlan) -> None:
        """Register and validate a multi-step saga DAG plan."""
        if plan.plan_id in self._plans:
            raise DuplicatePlanError()
        if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
            raise InvalidPlanError()
        self._validate_plan(plan)
        self._plans[plan.plan_id] = plan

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
        if plan_id not in self._plans:
            raise UnknownPlanError()
        self._validate_payload(payload)
        if idempotency_key in self._idempotency:
            existing = self._sagas[self._idempotency[idempotency_key]]
            if (
                existing.saga_id == saga_id
                and existing.plan_id == plan_id
                and existing.payload == payload
            ):
                return existing.status
            raise IdempotencyConflictError()
        if saga_id in self._sagas:
            raise DuplicateSagaError()
        self._validate_dependencies(depends_on_sagas, saga_id)
        if deadline_tick is not None and deadline_tick <= self._tick:
            raise InvalidTickError()
        if self._account_nonterminal_count(payload.account_id) >= self._max_per_account:
            raise QuotaExceededError()
        state = self._make_state(
            saga_id, plan_id, idempotency_key, payload, priority, depends_on_sagas, isolation, deadline_tick
        )
        self._emit(state, audit_journal.JournalEventKind.SAGA_STARTED, StepId(""), "saga started")
        self._register_state(state)
        self._admit_queued()
        return state.status

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        state = self._sagas.get(saga_id)
        if state is None:
            raise UnknownSagaError()
        if state.status == SagaStatus.QUEUED:
            raise SagaQueuedError()
        if state.status in _TERMINAL_STATUSES:
            raise SagaTerminalError()
        if state.status == SagaStatus.COMPENSATING:
            self._compensation_step(state)
        else:
            self._forward_wave(state)
        self._admit_queued()
        return state.status

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward waves and any required compensations or post-pivot retries until terminal."""
        state = self._sagas.get(saga_id)
        if state is None:
            raise UnknownSagaError()
        if state.status == SagaStatus.QUEUED:
            raise SagaQueuedError()
        if state.status in _TERMINAL_STATUSES:
            raise SagaTerminalError()
        self._drive(state)
        return state.status

    @operation
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        state = self._sagas.get(saga_id)
        if state is None:
            raise UnknownSagaError()
        if state.status in _TERMINAL_STATUSES:
            raise SagaTerminalError()
        plan = self._plans[state.plan_id]
        if self._pivot_completed(state, plan):
            raise PivotReachedError()
        if state.status == SagaStatus.QUEUED:
            state.status = SagaStatus.COMPENSATED
            self._finalize(state)
            return state.status
        self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, StepId(""), "saga aborted")
        if not self._actionable_compensations(state, plan):
            state.status = SagaStatus.COMPENSATED
            self._finalize(state)
        else:
            state.status = SagaStatus.COMPENSATING
        self._admit_queued()
        return state.status

    @operation
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        if extra_retries <= 0:
            raise InvalidPayloadError()
        state = self._sagas.get(saga_id)
        if state is None:
            raise UnknownSagaError()
        if state.status != SagaStatus.FAILED:
            raise InvalidSagaStateError()
        plan = self._plans[state.plan_id]
        if self._pivot_completed(state, plan):
            raise PivotReachedError()
        state.journal_epoch += 1
        state.event_seq = 0
        state.compensation_budget += extra_retries
        state.failed_steps = []
        if self._actionable_compensations(state, plan):
            state.status = SagaStatus.COMPENSATING
        else:
            state.status = SagaStatus.COMPENSATED
            self._finalize(state)
        return state.status

    @operation
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        """Advance the logical clock and expire sagas whose deadlines or uncommitted lease TTLs elapsed."""
        if ticks <= 0:
            raise InvalidTickError()
        self._tick += ticks
        expired: List[SagaId] = []
        for state in list(self._sagas.values()):
            if state.status in _TERMINAL_STATUSES:
                continue
            is_expired = state.deadline_tick is not None and self._tick >= state.deadline_tick
            if state.status != SagaStatus.QUEUED and state.leases:
                remaining: Dict[StepId, Tuple[inventory_lock.LeaseId, int]] = {}
                for step_id, lease in state.leases.items():
                    lease_id, ttl = lease
                    left = ttl - ticks
                    if left <= 0:
                        is_expired = True
                        left = 0
                    remaining[step_id] = (lease_id, left)
                state.leases = remaining
            if not is_expired:
                continue
            expired.append(state.saga_id)
            plan = self._plans[state.plan_id]
            if state.status == SagaStatus.QUEUED:
                state.status = SagaStatus.COMPENSATED
                self._finalize(state)
            elif self._pivot_completed(state, plan):
                state.status = SagaStatus.FAILED
                self._finalize(state)
            else:
                self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, StepId(""), "saga expired")
                state.status = SagaStatus.COMPENSATING
                if not self._actionable_compensations(state, plan):
                    state.status = SagaStatus.COMPENSATED
                    self._finalize(state)
        self._admit_queued()
        return tuple(sorted(expired, key=lambda value: str(value)))

    @operation
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status."""
        state = self._sagas.get(saga_id)
        if state is None:
            raise UnknownSagaError()
        plan = self._plans[state.plan_id]
        journal = get_singleton(audit_journal.AuditJournal)
        current_events: Tuple[audit_journal.JournalEvent, ...] = ()
        for epoch in range(state.journal_epoch + 1):
            try:
                events = journal.read_saga_events(self._journal_id(state, epoch))
            except audit_journal.JournalIOException:
                raise CoordinatorIOException() from None
            if epoch == state.journal_epoch:
                current_events = events
        if state.status not in _TERMINAL_STATUSES:
            for event in current_events:
                if event.kind != audit_journal.JournalEventKind.STEP_FAILED or not event.step_id:
                    continue
                failed_step = StepId(event.step_id)
                if failed_step in state.completed and failed_step not in state.compensated:
                    state.status = SagaStatus.FAILED
                    self._finalize(state)
                    return state.status
        lock = get_singleton(inventory_lock.InventoryLock)
        for step_id in list(state.leases):
            if step_id in state.compensated:
                continue
            lease_id, _ = state.leases[step_id]
            renewed = False
            attempts = 1 + plan.max_compensation_retries
            for attempt in range(attempts):
                try:
                    record = lock.extend_lease(lease_id, state.payload.ttl_ticks)
                    state.leases[step_id] = (lease_id, record.ttl_ticks)
                    renewed = True
                    break
                except inventory_lock.LockTimeoutException:
                    if attempt + 1 >= attempts:
                        break
                except inventory_lock.InventoryLockError:
                    break
            if not renewed:
                self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, step_id, "lease renewal failed")
                if self._pivot_completed(state, plan):
                    state.status = SagaStatus.FAILED
                    self._finalize(state)
                    return state.status
                state.status = SagaStatus.COMPENSATING
                if not self._actionable_compensations(state, plan):
                    state.status = SagaStatus.COMPENSATED
                    self._finalize(state)
                return state.status
        if state.status in _TERMINAL_STATUSES or state.status == SagaStatus.QUEUED:
            return state.status
        self._drive(state)
        return state.status

    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure."""
        if len(requests) == 0:
            raise InvalidBatchError()
        saga_ids = [item.saga_id for item in requests]
        keys = [item.idempotency_key for item in requests]
        if len(set(saga_ids)) != len(saga_ids) or len(set(keys)) != len(keys):
            raise InvalidBatchError()
        for item in requests:
            if item.plan_id not in self._plans:
                raise UnknownPlanError()
            self._validate_payload(item.payload)
        new_items: List[SagaBatchItem] = []
        batch_ids = {item.saga_id for item in requests}
        for item in requests:
            if item.saga_id in self._sagas:
                existing = self._sagas[item.saga_id]
                if (
                    existing.idempotency_key == item.idempotency_key
                    and existing.plan_id == item.plan_id
                    and existing.payload == item.payload
                ):
                    continue
                raise DuplicateSagaError()
            if item.idempotency_key in self._idempotency:
                existing = self._sagas[self._idempotency[item.idempotency_key]]
                if (
                    existing.saga_id == item.saga_id
                    and existing.plan_id == item.plan_id
                    and existing.payload == item.payload
                ):
                    continue
                raise IdempotencyConflictError()
            new_items.append(item)
        for item in requests:
            for dep in item.depends_on_sagas:
                if dep == item.saga_id:
                    raise InvalidSagaDependencyError()
                if dep in self._sagas:
                    if self._sagas[dep].status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                        raise InvalidSagaDependencyError()
                elif dep not in batch_ids:
                    raise InvalidSagaDependencyError()
            if item.deadline_tick is not None and item.deadline_tick <= self._tick:
                raise InvalidTickError()
        if self._batch_cycle_exists(requests):
            raise InvalidSagaDependencyError()
        increments: Dict[str, int] = {}
        for item in new_items:
            increments[item.payload.account_id] = increments.get(item.payload.account_id, 0) + 1
        for account, increment in increments.items():
            if self._account_nonterminal_count(account) + increment > self._max_per_account:
                raise QuotaExceededError()
        staged: List[_SagaState] = []
        for item in new_items:
            staged.append(
                self._make_state(
                    item.saga_id,
                    item.plan_id,
                    item.idempotency_key,
                    item.payload,
                    item.priority,
                    item.depends_on_sagas,
                    item.isolation,
                    item.deadline_tick,
                )
            )
        for state in staged:
            self._emit(state, audit_journal.JournalEventKind.SAGA_STARTED, StepId(""), "saga started")
        for state in staged:
            self._register_state(state)
        self._admit_queued()
        return tuple(self._sagas[item.saga_id].status for item in requests)

    @test_only
    @operation
    def saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        state = self._sagas.get(saga_id)
        if state is None:
            return None
        return state.status

    @test_only
    @operation
    def completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        state = self._sagas.get(saga_id)
        if state is None:
            return ()
        return tuple(state.completed)

    @test_only
    @operation
    def compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        state = self._sagas.get(saga_id)
        if state is None:
            return ()
        return tuple(state.compensated)

    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        ids = [state.saga_id for state in self._sagas.values() if state.status in _ACTIVE_STATUSES]
        return tuple(sorted(ids, key=lambda value: str(value)))

    @test_only
    @operation
    def queued_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        queued = [state for state in self._sagas.values() if state.status == SagaStatus.QUEUED]
        queued.sort(key=lambda state: (-state.priority, state.submission_seq))
        return tuple(state.saga_id for state in queued)

    @test_only
    @operation
    def plan_exists(self, plan_id: PlanId) -> bool:
        """Return True when plan_id is registered."""
        return plan_id in self._plans

    @test_only
    @operation
    def current_tick(self) -> int:
        """Return current logical clock tick."""
        return self._tick

    @test_only
    @operation
    def locked_resources(self) -> Tuple[str, ...]:
        """Return sorted tuple of resource keys currently locked by admitted SERIALIZABLE sagas."""
        return tuple(sorted(self._locked_keys()))

    def _make_state(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
    ) -> _SagaState:
        self._submission_counter += 1
        return _SagaState(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on,
            isolation,
            deadline_tick,
            self._submission_counter,
        )

    def _register_state(self, state: _SagaState) -> None:
        self._sagas[state.saga_id] = state
        self._idempotency[state.idempotency_key] = state.saga_id

    def _validate_plan(self, plan: SagaPlan) -> None:
        steps = plan.steps
        step_ids = [step.step_id for step in steps]
        if len(set(step_ids)) != len(step_ids):
            raise InvalidPlanError()
        known = set(step_ids)
        by_id: Dict[StepId, SagaStepDef] = {step.step_id: step for step in steps}
        for step in steps:
            for dep in step.depends_on:
                if dep not in known:
                    raise InvalidPlanError()
            if step.target_step is not None and step.target_step not in known:
                raise InvalidPlanError()
            if step.action == StepKind.HOLD_FUNDS:
                valid = step.compensation == CompensationKind.RELEASE_HOLD and step.target_step is None
            elif step.action == StepKind.CAPTURE_FUNDS:
                valid = step.compensation == CompensationKind.REFUND_HOLD and step.target_step is not None
            elif step.action == StepKind.RESERVE_STOCK:
                valid = step.compensation == CompensationKind.RELEASE_STOCK and step.target_step is None
            elif step.action in (StepKind.RENEW_LEASE, StepKind.COMMIT_STOCK):
                valid = step.compensation == CompensationKind.NONE and step.target_step is not None
            else:
                valid = step.compensation == CompensationKind.NONE and step.target_step is None
            if not valid:
                raise InvalidPlanError()
            if step.target_step is not None:
                target = by_id[step.target_step]
                if step.action == StepKind.CAPTURE_FUNDS and target.action != StepKind.HOLD_FUNDS:
                    raise InvalidPlanError()
                if step.action in (StepKind.RENEW_LEASE, StepKind.COMMIT_STOCK) and target.action != StepKind.RESERVE_STOCK:
                    raise InvalidPlanError()
                if not self._is_ancestor(by_id, step.target_step, step.step_id):
                    raise InvalidPlanError()
            if step.role in (StepRole.PIVOT, StepRole.RETRIABLE) and step.compensation != CompensationKind.NONE:
                raise InvalidPlanError()
        self._validate_acyclic(by_id)
        pivots = [step for step in steps if step.role == StepRole.PIVOT]
        for pivot in pivots:
            for other in pivots:
                if pivot.step_id == other.step_id:
                    continue
                if self._is_ancestor(by_id, pivot.step_id, other.step_id):
                    raise InvalidPlanError()
        for step in steps:
            if step.role != StepRole.COMPENSATABLE:
                continue
            for ancestor_id in self._ancestors(by_id, step.step_id):
                if by_id[ancestor_id].role in (StepRole.PIVOT, StepRole.RETRIABLE):
                    raise InvalidPlanError()

    def _validate_acyclic(self, by_id: Dict[StepId, SagaStepDef]) -> None:
        visiting: Set[StepId] = set()
        visited: Set[StepId] = set()

        def visit(step_id: StepId) -> None:
            if step_id in visited:
                return
            if step_id in visiting:
                raise InvalidPlanError()
            visiting.add(step_id)
            for dep in by_id[step_id].depends_on:
                visit(dep)
            visiting.discard(step_id)
            visited.add(step_id)

        for step_id in by_id:
            visit(step_id)

    def _ancestors(self, by_id: Dict[StepId, SagaStepDef], step_id: StepId) -> Set[StepId]:
        found: Set[StepId] = set()
        frontier = list(by_id[step_id].depends_on)
        while frontier:
            current = frontier.pop()
            if current in found:
                continue
            found.add(current)
            frontier.extend(by_id[current].depends_on)
        return found

    def _is_ancestor(self, by_id: Dict[StepId, SagaStepDef], ancestor: StepId, descendant: StepId) -> bool:
        return ancestor in self._ancestors(by_id, descendant)

    def _validate_payload(self, payload: SagaPayload) -> None:
        if not payload.account_id or not payload.currency or not payload.sku:
            raise InvalidPayloadError()
        if payload.amount <= 0 or payload.quantity <= 0 or payload.ttl_ticks <= 0:
            raise InvalidPayloadError()
        seen: Set[StepId] = set()
        for override in payload.step_overrides:
            if not override.step_id or not override.account_id or not override.currency or not override.sku:
                raise InvalidPayloadError()
            if override.amount <= 0 or override.quantity <= 0:
                raise InvalidPayloadError()
            if override.step_id in seen:
                raise InvalidPayloadError()
            seen.add(override.step_id)

    def _validate_dependencies(self, depends_on: Tuple[SagaId, ...], saga_id: SagaId) -> None:
        for dep in depends_on:
            if dep == saga_id:
                raise InvalidSagaDependencyError()
            if dep not in self._sagas:
                raise InvalidSagaDependencyError()
            if self._sagas[dep].status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                raise InvalidSagaDependencyError()

    def _batch_cycle_exists(self, requests: Sequence[SagaBatchItem]) -> bool:
        graph: Dict[SagaId, Tuple[SagaId, ...]] = {
            state.saga_id: state.depends_on for state in self._sagas.values()
        }
        for item in requests:
            graph[item.saga_id] = item.depends_on_sagas
        visiting: Set[SagaId] = set()
        visited: Set[SagaId] = set()

        def visit(node: SagaId) -> bool:
            if node in visited:
                return False
            if node in visiting:
                return True
            visiting.add(node)
            for dep in graph.get(node, ()):
                if visit(dep):
                    return True
            visiting.discard(node)
            visited.add(node)
            return False

        for node in graph:
            if visit(node):
                return True
        return False

    def _account_nonterminal_count(self, account_id: str) -> int:
        total = 0
        for state in self._sagas.values():
            if state.status in _TERMINAL_STATUSES:
                continue
            if state.payload.account_id == account_id:
                total += 1
        return total

    def _journal_id(self, state: _SagaState, epoch: Optional[int] = None) -> str:
        selected = state.journal_epoch if epoch is None else epoch
        if selected == 0:
            return str(state.saga_id)
        return f"{state.saga_id}#{selected}"

    def _emit(
        self,
        state: _SagaState,
        kind: audit_journal.JournalEventKind,
        step_id: StepId,
        detail: str,
    ) -> audit_journal.JournalEvent:
        journal = get_singleton(audit_journal.AuditJournal)
        state.event_seq += 1
        journal_id = self._journal_id(state)
        event_id = audit_journal.EventId(f"{journal_id}:evt:{state.event_seq}")
        try:
            return journal.append_event(journal_id, event_id, kind, str(step_id), detail)
        except audit_journal.JournalIOException:
            raise CoordinatorIOException() from None

    def _seal_terminal(self, state: _SagaState) -> None:
        journal = get_singleton(audit_journal.AuditJournal)
        journal_id = self._journal_id(state)
        try:
            journal.mark_terminal(
                journal_id,
                audit_journal.EventId(f"{journal_id}:terminal"),
                f"saga {state.status.value}",
            )
        except audit_journal.JournalIOException:
            raise CoordinatorIOException() from None

    def _finalize(self, state: _SagaState) -> None:
        self._seal_terminal(state)
        state.locked = ()
        if state.status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
            self._cascade_abort(state.saga_id)
        self._admit_queued()

    def _cascade_abort(self, culprit_id: SagaId) -> None:
        affected: List[_SagaState] = []
        seen: Set[SagaId] = set()
        frontier: List[SagaId] = [culprit_id]
        while frontier:
            current = frontier.pop()
            for state in self._sagas.values():
                if state.status in _TERMINAL_STATUSES:
                    continue
                if current not in state.depends_on or state.saga_id in seen:
                    continue
                seen.add(state.saga_id)
                affected.append(state)
                frontier.append(state.saga_id)
        for state in affected:
            plan = self._plans[state.plan_id]
            if state.status == SagaStatus.QUEUED:
                state.status = SagaStatus.COMPENSATED
                self._seal_terminal(state)
            elif self._pivot_completed(state, plan):
                state.status = SagaStatus.FAILED
                self._seal_terminal(state)
            elif state.status == SagaStatus.COMPENSATING:
                continue
            else:
                self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, StepId(""), "dependency aborted")
                state.status = SagaStatus.COMPENSATING
                if not self._actionable_compensations(state, plan):
                    state.status = SagaStatus.COMPENSATED
                    self._seal_terminal(state)

    def _active_count(self) -> int:
        return sum(1 for state in self._sagas.values() if state.status in _ACTIVE_STATUSES)

    def _locked_keys(self) -> Set[str]:
        keys: Set[str] = set()
        for state in self._sagas.values():
            if state.status in _ACTIVE_STATUSES:
                keys.update(state.locked)
        return keys

    def _resources(self, payload: SagaPayload) -> Tuple[str, ...]:
        keys: Set[str] = set()

        def add(account_id: str, currency: str, sku: str) -> None:
            keys.add(f"account:{account_id}:{currency}")
            keys.add(f"sku:{sku}")

        add(payload.account_id, payload.currency, payload.sku)
        for override in payload.step_overrides:
            add(override.account_id, override.currency, override.sku)
        return tuple(sorted(keys))

    def _dependencies_complete(self, state: _SagaState) -> bool:
        for dep in state.depends_on:
            if self._sagas[dep].status != SagaStatus.COMPLETED:
                return False
        return True

    def _locks_available(self, state: _SagaState) -> bool:
        if state.isolation != IsolationLevel.SERIALIZABLE:
            return True
        locked = self._locked_keys()
        return not any(key in locked for key in self._resources(state.payload))

    def _admit(self, state: _SagaState) -> None:
        state.status = SagaStatus.PENDING
        if state.isolation == IsolationLevel.SERIALIZABLE:
            state.locked = self._resources(state.payload)

    def _admit_queued(self) -> None:
        queued = [state for state in self._sagas.values() if state.status == SagaStatus.QUEUED]
        queued.sort(key=lambda state: (-state.priority, state.submission_seq))
        for state in queued:
            if self._active_count() >= self._max_active:
                break
            if not self._dependencies_complete(state):
                continue
            if not self._locks_available(state):
                continue
            self._admit(state)

    def _pivot_completed(self, state: _SagaState, plan: SagaPlan) -> bool:
        for step in plan.steps:
            if step.role == StepRole.PIVOT and step.step_id in state.completed:
                return True
        return False

    def _forward_wave(self, state: _SagaState) -> None:
        plan = self._plans[state.plan_id]
        state.status = SagaStatus.RUNNING
        completed = set(state.completed)
        ready = [
            step
            for step in plan.steps
            if step.step_id not in completed
            and step.step_id not in state.failed_steps
            and all(dep in completed for dep in step.depends_on)
        ]
        ready.sort(key=lambda step: str(step.step_id))
        for step in ready:
            if step.step_id in state.completed:
                continue
            if not self._run_forward_step(state, plan, step):
                return
        if all(step.step_id in state.completed for step in plan.steps):
            state.status = SagaStatus.COMPLETED
            self._finalize(state)

    def _run_forward_step(self, state: _SagaState, plan: SagaPlan, step: SagaStepDef) -> bool:
        pivot_done = self._pivot_completed(state, plan)
        attempts = 1
        if pivot_done and step.role == StepRole.RETRIABLE:
            attempts += plan.max_compensation_retries
        for attempt in range(attempts):
            try:
                self._dispatch_forward(state, step)
                return True
            except (ledger_vault.VaultUnavailableException, inventory_lock.LockTimeoutException):
                if attempt + 1 >= attempts:
                    break
            except (ledger_vault.LedgerVaultError, inventory_lock.InventoryLockError):
                break
        self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, step.step_id, "step failed")
        state.failed_steps.append(step.step_id)
        if pivot_done:
            state.status = SagaStatus.FAILED
            self._finalize(state)
        else:
            state.status = SagaStatus.COMPENSATING
        return False

    def _bind(self, state: _SagaState, step: SagaStepDef) -> Tuple[str, str, int, str, int]:
        for override in state.payload.step_overrides:
            if override.step_id == step.step_id:
                return override.account_id, override.currency, override.amount, override.sku, override.quantity
        payload = state.payload
        return payload.account_id, payload.currency, payload.amount, payload.sku, payload.quantity

    def _dispatch_forward(self, state: _SagaState, step: SagaStepDef) -> None:
        account_id, currency, amount, sku, quantity = self._bind(state, step)
        if step.action == StepKind.HOLD_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            hold_id = ledger_vault.HoldId(f"{state.saga_id}:{step.step_id}")
            vault.hold(hold_id, ledger_vault.AccountId(account_id), ledger_vault.CurrencyCode(currency), amount)
            state.holds[step.step_id] = hold_id
        elif step.action == StepKind.CAPTURE_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            hold_id = state.holds[self._target_step(step)]
            vault.capture(hold_id)
            state.holds[step.step_id] = hold_id
        elif step.action == StepKind.RESERVE_STOCK:
            lock = get_singleton(inventory_lock.InventoryLock)
            lease_id = inventory_lock.LeaseId(f"{state.saga_id}:{step.step_id}")
            record = lock.reserve(
                lease_id,
                inventory_lock.SkuId(sku),
                quantity,
                state.payload.ttl_ticks,
            )
            state.leases[step.step_id] = (lease_id, record.ttl_ticks)
        elif step.action == StepKind.RENEW_LEASE:
            lock = get_singleton(inventory_lock.InventoryLock)
            target = self._target_step(step)
            lease_id, _ = state.leases[target]
            record = lock.extend_lease(lease_id, state.payload.ttl_ticks)
            state.leases[target] = (lease_id, record.ttl_ticks)
        elif step.action == StepKind.COMMIT_STOCK:
            lock = get_singleton(inventory_lock.InventoryLock)
            target = self._target_step(step)
            lease_id, _ = state.leases[target]
            lock.commit(lease_id)
            del state.leases[target]
        state.completed.append(step.step_id)
        self._emit(state, audit_journal.JournalEventKind.STEP_COMPLETED, step.step_id, "step completed")

    def _target_step(self, step: SagaStepDef) -> StepId:
        if step.target_step is None:
            raise InvalidPlanError()
        return step.target_step

    def _compensation_order(self, plan: SagaPlan) -> List[SagaStepDef]:
        remaining: Dict[StepId, SagaStepDef] = {step.step_id: step for step in plan.steps}
        placed: Set[StepId] = set()
        order: List[SagaStepDef] = []
        while remaining:
            ready = sorted(
                (
                    step
                    for step in remaining.values()
                    if all(dep in placed for dep in step.depends_on)
                ),
                key=lambda step: str(step.step_id),
            )
            for step in ready:
                placed.add(step.step_id)
                order.append(step)
                del remaining[step.step_id]
        order.reverse()
        return order

    def _is_superseded(self, state: _SagaState, plan: SagaPlan, step: SagaStepDef) -> bool:
        if step.compensation == CompensationKind.RELEASE_HOLD:
            for other in plan.steps:
                if (
                    other.action == StepKind.CAPTURE_FUNDS
                    and other.target_step == step.step_id
                    and other.step_id in state.completed
                ):
                    return True
        if step.compensation == CompensationKind.RELEASE_STOCK:
            for other in plan.steps:
                if (
                    other.action == StepKind.COMMIT_STOCK
                    and other.target_step == step.step_id
                    and other.step_id in state.completed
                ):
                    return True
        return False

    def _actionable_compensations(self, state: _SagaState, plan: SagaPlan) -> List[SagaStepDef]:
        actionable: List[SagaStepDef] = []
        for step in self._compensation_order(plan):
            if step.compensation == CompensationKind.NONE:
                continue
            if step.step_id not in state.completed or step.step_id in state.compensated:
                continue
            if self._is_superseded(state, plan, step):
                continue
            actionable.append(step)
        return actionable

    def _compensation_step(self, state: _SagaState) -> None:
        plan = self._plans[state.plan_id]
        actionable = self._actionable_compensations(state, plan)
        if not actionable:
            state.status = SagaStatus.COMPENSATED
            self._finalize(state)
            return
        step = actionable[0]
        if self._run_compensation(state, plan, step):
            state.compensated.append(step.step_id)
            if not self._actionable_compensations(state, plan):
                state.status = SagaStatus.COMPENSATED
                self._finalize(state)

    def _run_compensation(self, state: _SagaState, plan: SagaPlan, step: SagaStepDef) -> bool:
        attempts = 1 + plan.max_compensation_retries + state.compensation_budget
        for attempt in range(attempts):
            try:
                self._dispatch_compensation(state, step)
                self._emit(state, audit_journal.JournalEventKind.STEP_COMPENSATED, step.step_id, "step compensated")
                return True
            except (ledger_vault.VaultUnavailableException, inventory_lock.LockTimeoutException):
                if attempt + 1 >= attempts:
                    break
            except (ledger_vault.LedgerVaultError, inventory_lock.InventoryLockError):
                break
        self._emit(state, audit_journal.JournalEventKind.STEP_FAILED, step.step_id, "compensation failed")
        state.failed_steps.append(step.step_id)
        state.status = SagaStatus.FAILED
        self._finalize(state)
        return False

    def _dispatch_compensation(self, state: _SagaState, step: SagaStepDef) -> None:
        if step.compensation == CompensationKind.RELEASE_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.release(state.holds[step.step_id])
        elif step.compensation == CompensationKind.REFUND_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.refund(state.holds[step.step_id])
        elif step.compensation == CompensationKind.RELEASE_STOCK:
            lock = get_singleton(inventory_lock.InventoryLock)
            lease_id, _ = state.leases[step.step_id]
            lock.release(lease_id)
            del state.leases[step.step_id]

    def _drive(self, state: _SagaState) -> None:
        while state.status not in _TERMINAL_STATUSES:
            if state.status == SagaStatus.COMPENSATING:
                self._compensation_step(state)
            else:
                self._forward_wave(state)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import saga_coord


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    @override
    @operation
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        super().configure_limits(max_active_sagas, max_per_account_sagas)

    @override
    @operation
    def register_saga_plan(self, plan: saga_coord.SagaPlan) -> None:
        """Validate and register a saga DAG plan."""
        super().register_saga_plan(plan)

    @override
    @operation
    def start_saga(
        self,
        saga_id: saga_coord.SagaId,
        plan_id: saga_coord.PlanId,
        idempotency_key: saga_coord.IdempotencyKey,
        payload: saga_coord.SagaPayload,
        priority: int = 0,
        depends_on_sagas: Tuple[saga_coord.SagaId, ...] = (),
        isolation: saga_coord.IsolationLevel = saga_coord.IsolationLevel.READ_COMMITTED,
        deadline_tick: Optional[int] = None,
    ) -> saga_coord.SagaStatus:
        """Start a saga instance idempotently and record its start in the audit journal."""
        return super().start_saga(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on_sagas,
            isolation,
            deadline_tick,
        )

    @override
    @operation
    def step_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        return super().step_saga(saga_id)

    @override
    @operation
    def run_to_completion(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Advance forward execution and any triggered compensations to a terminal status."""
        return super().run_to_completion(saga_id)

    @override
    @operation
    def abort_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        return super().abort_saga(saga_id)

    @override
    @operation
    def requeue_failed_saga(self, saga_id: saga_coord.SagaId, extra_retries: int) -> saga_coord.SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        return super().requeue_failed_saga(saga_id, extra_retries)

    @override
    @operation
    def advance_tick(self, ticks: int) -> Tuple[saga_coord.SagaId, ...]:
        """Advance logical clock and expire sagas whose deadlines or uncommitted lease TTLs elapsed."""
        return super().advance_tick(ticks)

    @override
    @operation
    def recover_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Reconcile saga state from the audit journal and drive to a consistent status."""
        return super().recover_saga(saga_id)

    @override
    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[saga_coord.SagaBatchItem],
    ) -> Tuple[saga_coord.SagaStatus, ...]:
        """Atomically validate and start a batch of saga requests."""
        return super().submit_saga_batch(requests)

    @override
    @test_only
    @operation
    def saga_status(self, saga_id: saga_coord.SagaId) -> Optional[saga_coord.SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        return super().saga_status(saga_id)

    @test_only
    @operation
    def completed_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        return super().completed_steps(saga_id)

    @test_only
    @operation
    def compensated_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        return super().compensated_steps(saga_id)

    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        return super().active_saga_ids()

    @test_only
    @operation
    def queued_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        return super().queued_saga_ids()

    @test_only
    @operation
    def plan_exists(self, plan_id: saga_coord.PlanId) -> bool:
        """Return True when plan_id is registered."""
        return super().plan_exists(plan_id)

    @test_only
    @operation
    def current_tick(self) -> int:
        """Return current logical clock tick."""
        return super().current_tick()

    @test_only
    @operation
    def locked_resources(self) -> Tuple[str, ...]:
        """Return sorted tuple of resource keys currently locked by admitted SERIALIZABLE sagas."""
        return super().locked_resources()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---

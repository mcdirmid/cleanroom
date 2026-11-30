# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_212851_deepseek-flash_saga_coord_pretense
# Timestamp: 2026-11-19T21:28:51.139665+00:00
# Benchmark Task: saga_coord
# Model: deepseek-flash (Tier 2)
# Methodology: pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,174,147
#   Cached Inbound Tokens:   173,488,128
#   Outbound Tokens:         789,088
#   Total Tokens:            175,451,363
#   Financial Cost ($USD):   $1.1700
#   Wall Clock Duration:     4764.93s
#   Step Latencies (s):      [63.7, 85.3, 128.3, 505.2, 521.4, 74.3, 164.1, 20.9, 31.6, 152.8, 191.8, 260.7, 202.1, 119.4, 244.6, 127.1, 87.4, 183.2, 84.7, 44.6, 140.3, 42.2, 65.8, 158.9, 95.0, 97.4, 73.9, 74.0, 105.7, 84.7, 73.9, 52.8, 108.0, 52.7, 42.1, 148.2, 44.6, 106.2, 52.8, 52.8, 63.5, 42.1, 42.0, 105.9, 52.8, 31.3, 74.1, 148.3, 10.1, 66.2, 53.1, 149.5, 42.3, 42.3, 53.1, 42.5, 20.8, 44.7, 42.4, 42.2, 20.8, 20.7]
#   Role Execution Rounds:   lib: 2, pretense:implementation: 18, pretense:interface: 6, pretense_coverage: 3, pretense_qa: 8, pretense_spec_qa: 25 (Total: 62)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: audit_journal.py ===
"""Low-level interface types and contracts for the saga audit journal."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Protocol, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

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
class AuditJournal(InTier[SystemTier], Protocol):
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
# LAST_CLEANED: 2026-11-19T21:29:02Z
# LAST_CHANGED: 2026-11-19T21:36:56Z
# CHANGES:
# - [2026-11-19T21:36:56Z] [kind:new] [Lines: 1-2, 5-7, 9-107] Delta: Define audit journal event kinds, immutable event record, domain errors, and the append-only idempotent journal protocol. | Why: Interface parity with the low-level audit journal specification.
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
"""Sharded SKU reservation interface types and domain errors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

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
class InventoryLock(InTier[SystemTier], Protocol):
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
# LAST_CLEANED: 2026-11-19T21:29:02Z
# LAST_CHANGED: 2026-11-19T21:37:02Z
# CHANGES:
# - [2026-11-19T21:37:02Z] [kind:new] [Lines: 1-2, 5-7, 9-142] Delta: Define SKU lease status, immutable lease record, domain errors, and the sharded reservation protocol with reserve/commit/release/extend operations. | Why: Interface parity with the low-level inventory lock specification.
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
"""Multi-currency escrow interface types and domain errors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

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
class LedgerVault(InTier[SystemTier], Protocol):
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
# LAST_CLEANED: 2026-11-19T21:29:02Z
# LAST_CHANGED: 2026-11-19T21:37:08Z
# CHANGES:
# - [2026-11-19T21:37:08Z] [kind:new] [Lines: 1-2, 5-7, 9-144] Delta: Define escrow hold status, immutable hold record, domain errors, and the multi-currency escrow protocol with hold/capture/release/refund operations. | Why: Interface parity with the low-level ledger vault specification.
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
"""Saga coordinator: domain types plus the distributed saga execution engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, NewType, Optional, Sequence, Set, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier, get_singleton

from .audit_journal import AuditJournal, JournalEvent, JournalEventKind
from .inventory_lock import InventoryLock, LeaseId, LockTimeoutException, SkuId
from .ledger_vault import AccountId, CurrencyCode, HoldId, LedgerVault, VaultUnavailableException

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
    """Domain payload supplying account, currency, amount, SKU, quantity, lease TTL, and overrides."""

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
    """Raised when a saga_id is already bound to a different idempotency_key."""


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


_TERMINAL_STATUSES = frozenset({SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED})
_ADMITTED_STATUSES = frozenset(
    {SagaStatus.PENDING, SagaStatus.RUNNING, SagaStatus.COMPENSATING}
)
_ROLE_ORDER = {
    StepRole.COMPENSATABLE: 0,
    StepRole.PIVOT: 1,
    StepRole.RETRIABLE: 2,
}


@dataclass
class _SagaState:
    """Mutable bookkeeping for a single saga instance."""

    saga_id: SagaId
    plan_id: PlanId
    idempotency_key: IdempotencyKey
    payload: SagaPayload
    priority: int
    depends_on_sagas: Tuple[SagaId, ...]
    isolation: IsolationLevel
    deadline_tick: Optional[int]
    submission_order: int
    status: SagaStatus = SagaStatus.QUEUED
    completed: List[StepId] = field(default_factory=list)
    compensated: List[StepId] = field(default_factory=list)
    pivot_done: bool = False
    comp_retries: int = 0
    lease_ttls: Dict[StepId, int] = field(default_factory=dict)
    committed: Set[StepId] = field(default_factory=set)
    hold_ids: Dict[StepId, HoldId] = field(default_factory=dict)
    lease_ids: Dict[StepId, LeaseId] = field(default_factory=dict)
    event_seq: int = 0
    journal_epoch: int = 0


@poly_type
class SagaCoordinator(InTier[SystemTier]):
    """Distributed saga coordinator in the system tier."""

    def __init__(self) -> None:
        self._plans: Dict[PlanId, SagaPlan] = {}
        self._sagas: Dict[SagaId, _SagaState] = {}
        self._idempotency: Dict[IdempotencyKey, SagaId] = {}
        self._locks: Dict[SagaId, Set[str]] = {}
        self._tick = 0
        self._submission_order = 0
        self._max_active_sagas = 1_000_000
        self._max_per_account_sagas = 1_000_000

    # ------------------------------------------------------------------
    # Lifecycle-visible bookkeeping helpers
    # ------------------------------------------------------------------

    @operation
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        if max_active_sagas <= 0 or max_per_account_sagas <= 0:
            raise InvalidSagaStateError("configured limits must be positive")
        self._max_active_sagas = max_active_sagas
        self._max_per_account_sagas = max_per_account_sagas
        self._admit_queued()

    @operation
    def register_saga_plan(self, plan: SagaPlan) -> None:
        """Register and validate a multi-step saga DAG plan."""
        if self.plan_exists(plan.plan_id):
            raise DuplicatePlanError(f"plan {plan.plan_id!r} is already registered")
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
        """Start a saga instance idempotently, admitting or queuing based on capacity."""
        if not self.plan_exists(plan_id):
            raise UnknownPlanError(f"plan {plan_id!r} is not registered")
        self._validate_payload(payload)
        # An identical re-submission is idempotent and returns the recorded status first.
        existing_id = self._idempotency.get(idempotency_key)
        if existing_id is not None:
            existing = self._sagas[existing_id]
            if (
                existing.saga_id != saga_id
                or existing.plan_id != plan_id
                or existing.payload != payload
            ):
                raise IdempotencyConflictError(
                    f"idempotency key {idempotency_key!r} is bound to a different saga definition"
                )
            return existing.status
        self._check_duplicate_saga(saga_id, idempotency_key)
        self._check_dependencies(saga_id, depends_on_sagas)
        self._check_deadline(deadline_tick)
        self._check_quota([payload.account_id])
        saga = self._create_saga(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on_sagas,
            isolation,
            deadline_tick,
        )
        self._admit_queued()
        return saga.status

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        saga = self._require_saga(saga_id)
        if saga.status is SagaStatus.QUEUED:
            raise SagaQueuedError(f"saga {saga_id!r} is still queued")
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError(f"saga {saga_id!r} is already terminal")
        if saga.status is SagaStatus.COMPENSATING:
            return self._step_compensation(saga)
        return self._step_forward(saga)

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward waves and any required compensations until terminal."""
        saga = self._require_saga(saga_id)
        if saga.status is SagaStatus.QUEUED:
            raise SagaQueuedError(f"saga {saga_id!r} is still queued")
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError(f"saga {saga_id!r} is already terminal")
        return self._drive(saga)

    @operation
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        saga = self._require_saga(saga_id)
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError(f"saga {saga_id!r} is already terminal")
        if saga.pivot_done:
            raise PivotReachedError(f"saga {saga_id!r} already completed its pivot step")
        if saga.status is SagaStatus.QUEUED:
            self._seal(saga, SagaStatus.COMPENSATED, "queued saga aborted")
            return saga.status
        self._record_event(saga, JournalEventKind.STEP_FAILED, "", "abort requested")
        self._enter_compensation(saga, "abort requested")
        self._cascade_abort(saga.saga_id)
        return saga.status

    @operation
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        if extra_retries <= 0:
            raise InvalidPayloadError("extra_retries must be positive")
        saga = self._require_saga(saga_id)
        if saga.status is not SagaStatus.FAILED:
            raise InvalidSagaStateError(f"saga {saga_id!r} is not failed")
        if saga.pivot_done:
            raise PivotReachedError(f"saga {saga_id!r} already completed its pivot step")
        saga.journal_epoch += 1
        saga.comp_retries = extra_retries
        saga.status = SagaStatus.COMPENSATING
        if not self._pending_compensations(saga):
            self._seal(saga, SagaStatus.COMPENSATED, "reopened saga has no work left")
        return saga.status

    @operation
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        """Advance the logical clock and expire sagas whose deadlines or lease TTLs elapsed."""
        if ticks <= 0:
            raise InvalidTickError("ticks must be positive")
        self._tick += ticks
        expired: Set[SagaId] = set()
        for saga in self._sagas.values():
            if saga.status not in _ADMITTED_STATUSES:
                if saga.status is SagaStatus.QUEUED and self._deadline_passed(saga):
                    expired.add(saga.saga_id)
                continue
            lease_expired = False
            for step_id, ttl in list(saga.lease_ttls.items()):
                remaining = ttl - ticks
                if remaining <= 0:
                    saga.lease_ttls[step_id] = 0
                    lease_expired = True
                else:
                    saga.lease_ttls[step_id] = remaining
            if lease_expired or self._deadline_passed(saga):
                expired.add(saga.saga_id)
        for expired_id in sorted(expired, key=lambda value: str(value)):
            saga = self._sagas.get(expired_id)
            if saga is None or saga.status in _TERMINAL_STATUSES:
                continue
            self._expire_saga(saga)
        self._admit_queued()
        return tuple(sorted(expired, key=lambda value: str(value)))

    @operation
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status."""
        saga = self._require_saga(saga_id)
        events: List[JournalEvent] = []
        for epoch in range(saga.journal_epoch + 1):
            events.extend(self._read_events(saga.saga_id, epoch))
        if self._history_has_unsealed_failure(saga, events):
            self._seal(saga, SagaStatus.FAILED, "recovered unsealed step failure")
            return saga.status
        if saga.status in _TERMINAL_STATUSES or saga.status is SagaStatus.QUEUED:
            return saga.status
        self._renew_active_leases(saga)
        if saga.status in _TERMINAL_STATUSES:
            return saga.status
        return self._drive(saga)

    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure."""
        items = list(requests)
        self._validate_batch(items)
        statuses: List[SagaStatus] = []
        created: List[_SagaState] = []
        try:
            for item in items:
                existing = self._sagas.get(item.saga_id)
                if existing is not None:
                    statuses.append(existing.status)
                    continue
                key_saga = self._idempotency.get(item.idempotency_key)
                if key_saga is not None:
                    statuses.append(self._sagas[key_saga].status)
                    continue
                saga = self._create_saga(
                    item.saga_id,
                    item.plan_id,
                    item.idempotency_key,
                    item.payload,
                    item.priority,
                    item.depends_on_sagas,
                    item.isolation,
                    item.deadline_tick,
                )
                created.append(saga)
                statuses.append(saga.status)
        except CoordinatorIOException:
            for saga in created:
                self._sagas.pop(saga.saga_id, None)
                self._idempotency.pop(saga.idempotency_key, None)
                self._locks.pop(saga.saga_id, None)
            raise
        self._admit_queued()
        return tuple(self._sagas[item.saga_id].status for item in items)

    # ------------------------------------------------------------------
    # Test-only observability queries
    # ------------------------------------------------------------------

    @test_only
    @operation
    def saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        saga = self._sagas.get(saga_id)
        return None if saga is None else saga.status

    @test_only
    @operation
    def completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        saga = self._sagas.get(saga_id)
        return () if saga is None else tuple(saga.completed)

    @test_only
    @operation
    def compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        saga = self._sagas.get(saga_id)
        return () if saga is None else tuple(saga.compensated)

    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        active = [saga.saga_id for saga in self._sagas.values() if saga.status in _ADMITTED_STATUSES]
        return tuple(sorted(active, key=lambda value: str(value)))

    @test_only
    @operation
    def queued_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        queued = [saga for saga in self._sagas.values() if saga.status is SagaStatus.QUEUED]
        queued.sort(key=lambda saga: (-saga.priority, saga.submission_order))
        return tuple(saga.saga_id for saga in queued)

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
        locked: Set[str] = set()
        for saga in self._sagas.values():
            if saga.status in _ADMITTED_STATUSES:
                locked.update(self._locks.get(saga.saga_id, set()))
        return tuple(sorted(locked))

    # ------------------------------------------------------------------
    # Journal hooks overridden by the concrete implementation
    # ------------------------------------------------------------------

    def _record_event(
        self,
        saga: _SagaState,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> None:
        """Record a journal event; the base coordinator keeps no durable history."""
        return None

    def _record_terminal(self, saga: _SagaState, detail: str) -> None:
        """Seal the saga's journal stream; the base coordinator keeps no durable history."""
        return None

    def _read_events(self, saga_id: SagaId, epoch: int) -> Tuple[JournalEvent, ...]:
        """Read durable journal events for one epoch; the base coordinator has none."""
        return ()

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def _validate_plan(self, plan: SagaPlan) -> None:
        """Validate DAG structure, pivot ordering, and action/compensation pairings."""
        if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
            raise InvalidPlanError("plan must declare steps and a non-negative retry budget")
        steps: Dict[StepId, SagaStepDef] = {}
        for step in plan.steps:
            if step.step_id in steps:
                raise InvalidPlanError(f"duplicate step id {step.step_id!r}")
            steps[step.step_id] = step
        for step in plan.steps:
            for dependency in step.depends_on:
                if dependency not in steps:
                    raise InvalidPlanError(
                        f"step {step.step_id!r} depends on unknown step {dependency!r}"
                    )
            self._validate_pairing(step, steps)
        self._validate_acyclic(plan)
        self._validate_roles(plan)

    def _validate_pairing(
        self, step: SagaStepDef, steps: Dict[StepId, SagaStepDef]
    ) -> None:
        """Validate the declared action, compensation, and target pairing."""
        if step.role in (StepRole.PIVOT, StepRole.RETRIABLE):
            if step.compensation is not CompensationKind.NONE:
                raise InvalidPlanError(
                    f"step {step.step_id!r} must not declare a compensation outside the compensatable region"
                )
        if step.action is StepKind.HOLD_FUNDS:
            if step.compensation not in (CompensationKind.RELEASE_HOLD, CompensationKind.NONE):
                raise InvalidPlanError(
                    f"step {step.step_id!r} declares an incompatible hold compensation"
                )
            if step.target_step is not None:
                raise InvalidPlanError(f"step {step.step_id!r} must not declare a target step")
        elif step.action is StepKind.CAPTURE_FUNDS:
            if step.compensation not in (CompensationKind.REFUND_HOLD, CompensationKind.NONE):
                raise InvalidPlanError(
                    f"step {step.step_id!r} declares an incompatible capture compensation"
                )
            self._require_target(step, steps, StepKind.HOLD_FUNDS)
        elif step.action is StepKind.RESERVE_STOCK:
            if step.compensation not in (CompensationKind.RELEASE_STOCK, CompensationKind.NONE):
                raise InvalidPlanError(
                    f"step {step.step_id!r} declares an incompatible reserve compensation"
                )
            if step.target_step is not None:
                raise InvalidPlanError(f"step {step.step_id!r} must not declare a target step")
        elif step.action is StepKind.RENEW_LEASE:
            if step.compensation is not CompensationKind.NONE:
                raise InvalidPlanError(
                    f"step {step.step_id!r} renews a lease and must not be compensated"
                )
            self._require_target(step, steps, StepKind.RESERVE_STOCK)
        elif step.action is StepKind.COMMIT_STOCK:
            if step.compensation is not CompensationKind.NONE:
                raise InvalidPlanError(
                    f"step {step.step_id!r} commits stock and must not be compensated"
                )
            self._require_target(step, steps, StepKind.RESERVE_STOCK)
        elif step.action is StepKind.NOOP:
            if step.compensation is not CompensationKind.NONE:
                raise InvalidPlanError(f"step {step.step_id!r} is inert and cannot be compensated")
            if step.target_step is not None:
                raise InvalidPlanError(f"step {step.step_id!r} must not declare a target step")

    def _require_target(
        self,
        step: SagaStepDef,
        steps: Dict[StepId, SagaStepDef],
        expected: StepKind,
    ) -> None:
        """Require that a step targets an earlier step of the expected action kind."""
        target = step.target_step
        if target is None or target not in steps:
            raise InvalidPlanError(f"step {step.step_id!r} requires a valid target step")
        if steps[target].action is not expected:
            raise InvalidPlanError(
                f"step {step.step_id!r} targets a step that is not a {expected.value} action"
            )
        if target == step.step_id:
            raise InvalidPlanError(f"step {step.step_id!r} cannot target itself")

    def _validate_acyclic(self, plan: SagaPlan) -> None:
        """Reject dependency cycles using a depth-first traversal over the plan."""
        order: Dict[StepId, int] = {}
        for step in plan.steps:
            self._visit_step(step.step_id, order, plan, set())

    def _visit_step(
        self,
        step_id: StepId,
        order: Dict[StepId, int],
        plan: SagaPlan,
        path: Set[StepId],
    ) -> None:
        """Depth-first cycle probe for one plan step."""
        if order.get(step_id) == 2:
            return
        if order.get(step_id) == 1 or step_id in path:
            raise InvalidPlanError(f"dependency cycle detected at step {step_id!r}")
        order[step_id] = 1
        step = self._find_step(plan, step_id)
        if step is None:
            raise InvalidPlanError(f"unknown step {step_id!r}")
        for dependency in step.depends_on:
            self._visit_step(dependency, order, plan, path | {step_id})
        order[step_id] = 2

    def _validate_roles(self, plan: SagaPlan) -> None:
        """Validate non-decreasing role order and at most one pivot on any path."""
        ranks: Dict[StepId, int] = {}
        pivots: Dict[StepId, int] = {}
        for step in plan.steps:
            self._role_profile(step.step_id, ranks, pivots, plan, set())

    def _role_profile(
        self,
        step_id: StepId,
        ranks: Dict[StepId, int],
        pivots: Dict[StepId, int],
        plan: SagaPlan,
        path: Set[StepId],
    ) -> Tuple[int, int]:
        """Compute max role rank and pivot count along any path ending at step_id."""
        if step_id in path:
            raise InvalidPlanError(f"dependency cycle detected at step {step_id!r}")
        if step_id in ranks:
            return ranks[step_id], pivots[step_id]
        step = self._find_step(plan, step_id)
        if step is None:
            raise InvalidPlanError(f"unknown step {step_id!r}")
        rank = _ROLE_ORDER[step.role]
        pivot_count = 1 if step.role is StepRole.PIVOT else 0
        for dependency in step.depends_on:
            dep_rank, dep_pivots = self._role_profile(
                dependency, ranks, pivots, plan, path | {step_id}
            )
            if dep_rank > rank:
                raise InvalidPlanError(
                    f"step {step_id!r} declares an invalid role ordering after its dependency"
                )
            pivot_count = max(pivot_count, dep_pivots + (1 if step.role is StepRole.PIVOT else 0))
        if pivot_count > 1:
            raise InvalidPlanError(f"multiple pivot steps detected on a path to {step_id!r}")
        ranks[step_id] = rank
        pivots[step_id] = pivot_count
        return rank, pivot_count

    def _find_step(self, plan: SagaPlan, step_id: StepId) -> Optional[SagaStepDef]:
        """Look up a step definition in a plan."""
        for step in plan.steps:
            if step.step_id == step_id:
                return step
        return None

    def _validate_payload(self, payload: SagaPayload) -> None:
        """Validate saga payload identifiers and numeric bounds."""
        if not payload.account_id or not payload.currency or not payload.sku:
            raise InvalidPayloadError("payload identifiers must be non-empty")
        if payload.amount <= 0 or payload.quantity <= 0 or payload.ttl_ticks <= 0:
            raise InvalidPayloadError("payload numeric fields must be positive")
        seen: Set[StepId] = set()
        for override in payload.step_overrides:
            if not override.step_id or not override.account_id or not override.currency:
                raise InvalidPayloadError("override identifiers must be non-empty")
            if not override.sku:
                raise InvalidPayloadError("override identifiers must be non-empty")
            if override.amount <= 0 or override.quantity <= 0:
                raise InvalidPayloadError("override numeric fields must be positive")
            if override.step_id in seen:
                raise InvalidPayloadError(f"duplicate override step id {override.step_id!r}")
            seen.add(override.step_id)

    def _check_idempotency(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> None:
        """Reject reuse of an idempotency key for a different saga definition."""
        existing_id = self._idempotency.get(idempotency_key)
        if existing_id is None:
            return
        existing = self._sagas[existing_id]
        if (
            existing.saga_id != saga_id
            or existing.plan_id != plan_id
            or existing.payload != payload
        ):
            raise IdempotencyConflictError(
                f"idempotency key {idempotency_key!r} is bound to a different saga definition"
            )

    def _check_duplicate_saga(self, saga_id: SagaId, idempotency_key: IdempotencyKey) -> None:
        """Reject reuse of a saga identifier with a different idempotency key."""
        existing = self._sagas.get(saga_id)
        if existing is not None and existing.idempotency_key != idempotency_key:
            raise DuplicateSagaError(f"saga {saga_id!r} already uses a different idempotency key")

    def _check_dependencies(self, saga_id: SagaId, dependencies: Tuple[SagaId, ...]) -> None:
        """Validate that referenced sagas exist and have not failed."""
        for dependency in dependencies:
            if dependency == saga_id:
                raise InvalidSagaDependencyError("a saga cannot depend on itself")
            saga = self._sagas.get(dependency)
            if saga is None:
                raise InvalidSagaDependencyError(f"unknown saga dependency {dependency!r}")
            if saga.status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                raise InvalidSagaDependencyError(
                    f"saga dependency {dependency!r} is already failed or compensated"
                )

    def _check_deadline(self, deadline_tick: Optional[int]) -> None:
        """Validate that a saga deadline lies strictly in the future."""
        if deadline_tick is not None and deadline_tick <= self._tick:
            raise InvalidTickError("deadline must be after the current tick")

    def _check_quota(
        self, account_ids: Sequence[str], exclude: Optional[Set[SagaId]] = None
    ) -> None:
        """Validate the per-account concurrent saga quota for the supplied accounts."""
        skipped = exclude or set()
        counts: Dict[str, int] = {}
        for saga in self._sagas.values():
            if saga.saga_id in skipped:
                continue
            if saga.status in _ADMITTED_STATUSES:
                counts[saga.payload.account_id] = counts.get(saga.payload.account_id, 0) + 1
        for account_id in account_ids:
            counts[account_id] = counts.get(account_id, 0) + 1
        for count in counts.values():
            if count > self._max_per_account_sagas:
                raise QuotaExceededError("per-account saga quota would be exceeded")

    def _validate_batch(self, items: List[SagaBatchItem]) -> None:
        """Validate an atomic saga batch before mutating any coordinator state."""
        if len(items) == 0:
            raise InvalidBatchError("batch must not be empty")
        saga_ids: Set[SagaId] = set()
        keys: Set[IdempotencyKey] = set()
        for item in items:
            if item.saga_id in saga_ids:
                raise InvalidBatchError(f"duplicate saga id {item.saga_id!r} in batch")
            if item.idempotency_key in keys:
                raise InvalidBatchError(f"duplicate idempotency key {item.idempotency_key!r} in batch")
            saga_ids.add(item.saga_id)
            keys.add(item.idempotency_key)
        for item in items:
            if not self.plan_exists(item.plan_id):
                raise UnknownPlanError(f"plan {item.plan_id!r} is not registered")
            self._validate_payload(item.payload)
        for item in items:
            existing = self._sagas.get(item.saga_id)
            if existing is not None:
                if (
                    existing.idempotency_key != item.idempotency_key
                    or existing.plan_id != item.plan_id
                    or existing.payload != item.payload
                ):
                    raise DuplicateSagaError(
                        f"saga {item.saga_id!r} already exists with a different definition"
                    )
                continue
            bound = self._idempotency.get(item.idempotency_key)
            if bound is not None:
                other = self._sagas[bound]
                if other.saga_id != item.saga_id or other.plan_id != item.plan_id or other.payload != item.payload:
                    raise IdempotencyConflictError(
                        f"idempotency key {item.idempotency_key!r} is bound to a different saga"
                    )
        for item in items:
            self._validate_batch_dependencies(item, saga_ids)
        self._detect_batch_cycle(items)
        for item in items:
            self._check_deadline(item.deadline_tick)
        # Only freshly created items consume additional per-account quota.
        fresh_accounts: List[str] = []
        for item in items:
            if item.saga_id in self._sagas:
                continue
            if item.idempotency_key in self._idempotency:
                continue
            fresh_accounts.append(item.payload.account_id)
        self._check_quota(fresh_accounts)

    def _validate_batch_dependencies(
        self, item: SagaBatchItem, batch_ids: Set[SagaId]
    ) -> None:
        """Validate one batch item's cross-saga dependencies."""
        for dependency in item.depends_on_sagas:
            if dependency == item.saga_id:
                raise InvalidSagaDependencyError("a saga cannot depend on itself")
            if dependency in batch_ids:
                continue
            saga = self._sagas.get(dependency)
            if saga is None:
                raise InvalidSagaDependencyError(f"unknown saga dependency {dependency!r}")
            if saga.status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                raise InvalidSagaDependencyError(
                    f"saga dependency {dependency!r} is already failed or compensated"
                )

    def _detect_batch_cycle(self, items: List[SagaBatchItem]) -> None:
        """Probe for dependency cycles spanning existing and batch sagas."""
        graph: Dict[SagaId, Tuple[SagaId, ...]] = {}
        for saga_id, saga in self._sagas.items():
            graph[saga_id] = saga.depends_on_sagas
        for item in items:
            graph[item.saga_id] = item.depends_on_sagas
        visiting: Set[SagaId] = set()
        visited: Set[SagaId] = set()

        def visit(node: SagaId) -> None:
            if node in visited:
                return
            if node in visiting:
                raise InvalidSagaDependencyError("cyclic cross-saga dependency detected")
            visiting.add(node)
            for dependency in graph.get(node, ()):
                if dependency in graph:
                    visit(dependency)
            visiting.discard(node)
            visited.add(node)

        for node in graph:
            visit(node)

    # ------------------------------------------------------------------
    # Saga creation and admission
    # ------------------------------------------------------------------

    def _create_saga(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on_sagas: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
    ) -> _SagaState:
        """Create a queued saga record and record its start event."""
        saga = _SagaState(
            saga_id=saga_id,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            priority=priority,
            depends_on_sagas=depends_on_sagas,
            isolation=isolation,
            deadline_tick=deadline_tick,
            submission_order=self._next_submission_order(),
        )
        self._sagas[saga_id] = saga
        self._idempotency[idempotency_key] = saga_id
        try:
            self._record_event(
                saga, JournalEventKind.SAGA_STARTED, "", "saga admitted to coordinator"
            )
        except CoordinatorIOException:
            # A failed durable write must not retain partially created saga state.
            self._sagas.pop(saga_id, None)
            self._idempotency.pop(idempotency_key, None)
            self._locks.pop(saga_id, None)
            raise
        return saga

    def _next_submission_order(self) -> int:
        """Allocate a monotonically increasing submission sequence number."""
        order = self._submission_order
        self._submission_order += 1
        return order

    def _admit_queued(self) -> None:
        """Admit eligible queued sagas in priority order until capacity is exhausted."""
        progress = True
        while progress:
            progress = False
            for saga in self._ordered_queue():
                if self._can_admit(saga):
                    self._admit(saga)
                    progress = True
                    break

    def _ordered_queue(self) -> List[_SagaState]:
        """Return queued sagas in deterministic admission order."""
        queued = [saga for saga in self._sagas.values() if saga.status is SagaStatus.QUEUED]
        queued.sort(key=lambda saga: (-saga.priority, saga.submission_order))
        return queued

    def _can_admit(self, saga: _SagaState) -> bool:
        """Test whether a queued saga may be admitted under current limits."""
        if saga.status is not SagaStatus.QUEUED:
            return False
        if not self._dependencies_completed(saga):
            return False
        if self._active_count() >= self._max_active_sagas:
            return False
        if self._account_active_count(saga.payload.account_id) >= self._max_per_account_sagas:
            return False
        if saga.isolation is IsolationLevel.SERIALIZABLE:
            own = self._resource_keys(saga)
            for other in self._sagas.values():
                if other.saga_id == saga.saga_id or other.status not in _ADMITTED_STATUSES:
                    continue
                if self._locks.get(other.saga_id, set()) & own:
                    return False
        return True

    def _dependencies_completed(self, saga: _SagaState) -> bool:
        """Return True when every cross-saga dependency is completed."""
        for dependency in saga.depends_on_sagas:
            other = self._sagas.get(dependency)
            if other is None or other.status is not SagaStatus.COMPLETED:
                return False
        return True

    def _admit(self, saga: _SagaState) -> None:
        """Admit a queued saga as pending, acquiring resource locks when required."""
        saga.status = SagaStatus.PENDING
        if saga.isolation is IsolationLevel.SERIALIZABLE:
            self._locks[saga.saga_id] = self._resource_keys(saga)

    def _active_count(self) -> int:
        """Count admitted non-terminal sagas."""
        return sum(1 for saga in self._sagas.values() if saga.status in _ADMITTED_STATUSES)

    def _account_active_count(self, account_id: str) -> int:
        """Count admitted non-terminal sagas for one account."""
        return sum(
            1
            for saga in self._sagas.values()
            if saga.status in _ADMITTED_STATUSES and saga.payload.account_id == account_id
        )

    def _resource_keys(self, saga: _SagaState) -> Set[str]:
        """Derive the exclusive resource keys bound to a saga's payload."""
        keys: Set[str] = {
            f"account:{saga.payload.account_id}:{saga.payload.currency}",
            f"stock:{saga.payload.sku}",
        }
        for override in saga.payload.step_overrides:
            keys.add(f"account:{override.account_id}:{override.currency}")
            keys.add(f"stock:{override.sku}")
        return keys

    # ------------------------------------------------------------------
    # Forward execution
    # ------------------------------------------------------------------

    def _step_forward(self, saga: _SagaState) -> SagaStatus:
        """Execute the current ready forward wave in lexicographical order."""
        plan = self._plan_for(saga)
        if saga.status is SagaStatus.PENDING:
            saga.status = SagaStatus.RUNNING
        ready = [
            step
            for step in plan.steps
            if step.step_id not in saga.completed
            and all(dependency in saga.completed for dependency in step.depends_on)
        ]
        ready.sort(key=lambda step: str(step.step_id))
        if not ready:
            if len(saga.completed) == len(plan.steps):
                self._seal(saga, SagaStatus.COMPLETED, "all saga steps completed")
            return saga.status
        for step in ready:
            failure = self._attempt_forward(saga, step)
            if failure is not None:
                self._handle_forward_failure(saga, step, failure)
                return saga.status
            saga.completed.append(step.step_id)
            self._record_event(saga, JournalEventKind.STEP_COMPLETED, str(step.step_id), "step completed")
            if step.role is StepRole.PIVOT:
                saga.pivot_done = True
            if len(saga.completed) == len(plan.steps):
                self._seal(saga, SagaStatus.COMPLETED, "all saga steps completed")
                return saga.status
        return saga.status

    def _attempt_forward(self, saga: _SagaState, step: SagaStepDef) -> Optional[str]:
        """Execute one forward step, retrying transient post-pivot failures."""
        plan = self._plan_for(saga)
        retries = 0
        if saga.pivot_done and step.role is StepRole.RETRIABLE:
            retries = plan.max_compensation_retries
        while True:
            try:
                self._apply_forward(saga, step)
                return None
            except (LockTimeoutException, VaultUnavailableException) as exc:
                if retries > 0:
                    retries -= 1
                    continue
                return str(exc)
            except PretenseSpecificationError as exc:
                return str(exc)

    def _apply_forward(self, saga: _SagaState, step: SagaStepDef) -> None:
        """Dispatch one forward step to its owning collaborator."""
        resources = self._step_resources(saga, step)
        account_id = AccountId(resources.account_id)
        currency = CurrencyCode(resources.currency)
        sku = SkuId(resources.sku)
        if step.action is StepKind.NOOP:
            return
        if step.action is StepKind.HOLD_FUNDS:
            ledger = get_singleton(LedgerVault)
            hold_id = HoldId(f"{saga.saga_id}:{step.step_id}")
            record = ledger.hold(hold_id, account_id, currency, resources.amount)
            saga.hold_ids[step.step_id] = record.hold_id
            return
        if step.action is StepKind.CAPTURE_FUNDS:
            ledger = get_singleton(LedgerVault)
            hold = self._target_hold(saga, step)
            ledger.capture(hold)
            return
        if step.action is StepKind.RESERVE_STOCK:
            inventory = get_singleton(InventoryLock)
            lease_id = LeaseId(f"{saga.saga_id}:{step.step_id}")
            record = inventory.reserve(
                lease_id,
                sku,
                resources.quantity,
                saga.payload.ttl_ticks,
            )
            saga.lease_ids[step.step_id] = record.lease_id
            saga.lease_ttls[step.step_id] = record.ttl_ticks
            return
        if step.action is StepKind.RENEW_LEASE:
            inventory = get_singleton(InventoryLock)
            lease = self._target_lease(saga, step)
            inventory.extend_lease(lease, saga.payload.ttl_ticks)
            target = step.target_step
            if target is not None:
                saga.lease_ttls[target] = saga.lease_ttls.get(target, 0) + saga.payload.ttl_ticks
            return
        if step.action is StepKind.COMMIT_STOCK:
            inventory = get_singleton(InventoryLock)
            lease = self._target_lease(saga, step)
            inventory.commit(lease)
            target = step.target_step
            if target is not None:
                saga.committed.add(target)
                saga.lease_ttls.pop(target, None)
            return

    def _handle_forward_failure(
        self, saga: _SagaState, step: SagaStepDef, reason: str
    ) -> None:
        """Route a forward step failure to compensation or terminal failure."""
        self._record_event(saga, JournalEventKind.STEP_FAILED, str(step.step_id), reason)
        if saga.pivot_done and step.role is StepRole.RETRIABLE:
            self._seal(saga, SagaStatus.FAILED, reason)
            return
        self._enter_compensation(saga, reason)

    def _step_resources(self, saga: _SagaState, step: SagaStepDef) -> StepResourceOverride:
        """Resolve the effective resource binding for one step."""
        for override in saga.payload.step_overrides:
            if override.step_id == step.step_id:
                return override
        return StepResourceOverride(
            step_id=step.step_id,
            account_id=saga.payload.account_id,
            currency=saga.payload.currency,
            amount=saga.payload.amount,
            sku=saga.payload.sku,
            quantity=saga.payload.quantity,
        )

    def _target_hold(self, saga: _SagaState, step: SagaStepDef) -> HoldId:
        """Resolve the hold identifier created by a step's target."""
        target = step.target_step
        if target is None or target not in saga.hold_ids:
            raise InvalidPlanError(f"step {step.step_id!r} has no recorded target hold")
        return saga.hold_ids[target]

    def _target_lease(self, saga: _SagaState, step: SagaStepDef) -> LeaseId:
        """Resolve the lease identifier created by a step's target."""
        target = step.target_step
        if target is None or target not in saga.lease_ids:
            raise InvalidPlanError(f"step {step.step_id!r} has no recorded target lease")
        return saga.lease_ids[target]

    # ------------------------------------------------------------------
    # Compensation execution
    # ------------------------------------------------------------------

    def _enter_compensation(self, saga: _SagaState, reason: str) -> None:
        """Transition a failed saga into compensation, or seal it when nothing remains."""
        plan = self._plan_for(saga)
        saga.status = SagaStatus.COMPENSATING
        saga.comp_retries = plan.max_compensation_retries
        if not self._pending_compensations(saga):
            self._seal(saga, SagaStatus.COMPENSATED, reason)

    def _step_compensation(self, saga: _SagaState) -> SagaStatus:
        """Execute the next reverse-topological compensation step."""
        pending = self._pending_compensations(saga)
        if not pending:
            self._seal(saga, SagaStatus.COMPENSATED, "all compensations completed")
            return saga.status
        step = pending[0]
        attempts = saga.comp_retries
        while True:
            try:
                self._apply_compensation(saga, step)
            except (LockTimeoutException, VaultUnavailableException) as exc:
                if attempts > 0:
                    attempts -= 1
                    saga.comp_retries = attempts
                    continue
                saga.comp_retries = 0
                self._record_event(
                    saga, JournalEventKind.STEP_FAILED, str(step.step_id), str(exc)
                )
                self._seal(saga, SagaStatus.FAILED, str(exc))
                return saga.status
            except PretenseSpecificationError as exc:
                self._record_event(
                    saga, JournalEventKind.STEP_FAILED, str(step.step_id), str(exc)
                )
                self._seal(saga, SagaStatus.FAILED, str(exc))
                return saga.status
            break
        saga.compensated.append(step.step_id)
        self._record_event(
            saga, JournalEventKind.STEP_COMPENSATED, str(step.step_id), "step compensated"
        )
        saga.lease_ttls.pop(step.step_id, None)
        if not self._pending_compensations(saga):
            self._seal(saga, SagaStatus.COMPENSATED, "all compensations completed")
        return saga.status

    def _apply_compensation(self, saga: _SagaState, step: SagaStepDef) -> None:
        """Dispatch one compensation action to its owning collaborator."""
        if step.compensation is CompensationKind.NONE:
            return
        if step.compensation is CompensationKind.RELEASE_HOLD:
            ledger = get_singleton(LedgerVault)
            ledger.release(self._own_hold(saga, step))
            return
        if step.compensation is CompensationKind.REFUND_HOLD:
            ledger = get_singleton(LedgerVault)
            ledger.refund(self._target_hold(saga, step))
            return
        if step.compensation is CompensationKind.RELEASE_STOCK:
            inventory = get_singleton(InventoryLock)
            inventory.release(self._own_lease(saga, step))
            return

    def _own_hold(self, saga: _SagaState, step: SagaStepDef) -> HoldId:
        """Resolve the hold identifier created by the compensated step itself."""
        hold = saga.hold_ids.get(step.step_id)
        if hold is None:
            raise InvalidPlanError(f"step {step.step_id!r} has no recorded hold")
        return hold

    def _own_lease(self, saga: _SagaState, step: SagaStepDef) -> LeaseId:
        """Resolve the lease identifier created by the compensated step itself."""
        lease = saga.lease_ids.get(step.step_id)
        if lease is None:
            raise InvalidPlanError(f"step {step.step_id!r} has no recorded lease")
        return lease

    def _pending_compensations(self, saga: _SagaState) -> List[SagaStepDef]:
        """Return remaining compensation steps in reverse execution order."""
        plan = self._plan_for(saga)
        pending: List[SagaStepDef] = []
        for step_id in reversed(saga.completed):
            if step_id in saga.compensated:
                continue
            step = self._find_step(plan, step_id)
            if step is None or step.compensation is CompensationKind.NONE:
                continue
            if self._is_superseded(saga, plan, step):
                continue
            pending.append(step)
        return pending

    def _is_superseded(self, saga: _SagaState, plan: SagaPlan, step: SagaStepDef) -> bool:
        """Return True when a later completed step already captured or committed the resource."""
        if step.compensation is CompensationKind.RELEASE_HOLD:
            for other_id in saga.completed:
                other = self._find_step(plan, other_id)
                if (
                    other is not None
                    and other.action is StepKind.CAPTURE_FUNDS
                    and other.target_step == step.step_id
                ):
                    return True
            return False
        if step.compensation is CompensationKind.RELEASE_STOCK:
            for other_id in saga.completed:
                other = self._find_step(plan, other_id)
                if (
                    other is not None
                    and other.action is StepKind.COMMIT_STOCK
                    and other.target_step == step.step_id
                ):
                    return True
            return False
        return False

    # ------------------------------------------------------------------
    # Terminal transitions, expiry, and cascading
    # ------------------------------------------------------------------

    def _seal(self, saga: _SagaState, status: SagaStatus, detail: str) -> None:
        """Seal a saga terminal, release its locks, cascade aborts, and admit queued work."""
        if saga.status in _TERMINAL_STATUSES:
            return
        saga.status = status
        self._locks.pop(saga.saga_id, None)
        saga.lease_ttls.clear()
        self._record_terminal(saga, detail)
        self._cascade_abort(saga.saga_id)
        self._admit_queued()

    def _expire_saga(self, saga: _SagaState) -> None:
        """Expire one saga whose deadline or uncommitted lease elapsed."""
        if saga.status is SagaStatus.QUEUED:
            self._seal(saga, SagaStatus.COMPENSATED, "queued saga deadline expired")
            return
        if saga.pivot_done:
            self._seal(saga, SagaStatus.FAILED, "post-pivot saga expired")
            return
        self._record_event(saga, JournalEventKind.STEP_FAILED, "", "saga expired")
        self._enter_compensation(saga, "saga expired")
        # Expiry aborts downstream dependents immediately, even while this saga
        # is still compensating rather than already sealed terminal.
        self._cascade_abort(saga.saga_id)

    def _cascade_abort(self, origin_id: SagaId) -> None:
        """Abort downstream sagas that depend on an aborting or failed saga."""
        origin = self._sagas.get(origin_id)
        if origin is None:
            return
        if origin.status not in (
            SagaStatus.COMPENSATING,
            SagaStatus.COMPENSATED,
            SagaStatus.FAILED,
        ):
            return
        for saga in list(self._sagas.values()):
            if origin_id not in saga.depends_on_sagas:
                continue
            if saga.status in _TERMINAL_STATUSES:
                continue
            if saga.status is SagaStatus.QUEUED:
                self._seal(saga, SagaStatus.COMPENSATED, "upstream saga aborted")
                self._cascade_abort(saga.saga_id)
                continue
            if saga.pivot_done:
                self._seal(saga, SagaStatus.FAILED, "upstream saga aborted")
                self._cascade_abort(saga.saga_id)
                continue
            self._record_event(saga, JournalEventKind.STEP_FAILED, "", "upstream saga aborted")
            self._enter_compensation(saga, "upstream saga aborted")
            self._cascade_abort(saga.saga_id)

    def _deadline_passed(self, saga: _SagaState) -> bool:
        """Return True when a saga's declared deadline has elapsed."""
        return saga.deadline_tick is not None and saga.deadline_tick <= self._tick

    # ------------------------------------------------------------------
    # Recovery and driving helpers
    # ------------------------------------------------------------------

    def _drive(self, saga: _SagaState) -> SagaStatus:
        """Drive a saga to a terminal status with deterministic forward progress."""
        for _ in range(10_000):
            if saga.status in _TERMINAL_STATUSES:
                return saga.status
            before_status = saga.status
            before_completed = len(saga.completed)
            before_compensated = len(saga.compensated)
            if saga.status is SagaStatus.COMPENSATING:
                self._step_compensation(saga)
            else:
                self._step_forward(saga)
            if (
                saga.status is before_status
                and len(saga.completed) == before_completed
                and len(saga.compensated) == before_compensated
            ):
                return saga.status
        return saga.status

    def _history_has_unsealed_failure(
        self, saga: _SagaState, events: List[JournalEvent]
    ) -> bool:
        """Return True when durable history records a failure that was never sealed."""
        for index, event in enumerate(events):
            if event.kind is not JournalEventKind.STEP_FAILED:
                continue
            if not event.step_id or event.step_id not in saga.completed:
                continue
            if event.step_id in saga.compensated:
                continue
            # A terminal seal recorded after the failure reconciles the history.
            if any(
                later.kind is JournalEventKind.SAGA_TERMINATED
                for later in events[index + 1 :]
            ):
                continue
            return True
        return False

    def _renew_active_leases(self, saga: _SagaState) -> None:
        """Extend active uncommitted stock leases, treating exhaustion as step failure."""
        plan = self._plan_for(saga)
        active_steps = [
            step
            for step in plan.steps
            if step.action is StepKind.RESERVE_STOCK
            and step.step_id in saga.completed
            and step.step_id not in saga.committed
            and step.step_id in saga.lease_ids
        ]
        if not active_steps:
            return
        inventory = get_singleton(InventoryLock)
        for step in active_steps:
            lease = saga.lease_ids[step.step_id]
            attempts = plan.max_compensation_retries
            while True:
                try:
                    inventory.extend_lease(lease, saga.payload.ttl_ticks)
                    saga.lease_ttls[step.step_id] = saga.payload.ttl_ticks
                    break
                except LockTimeoutException as exc:
                    if attempts > 0:
                        attempts -= 1
                        continue
                    self._record_event(
                        saga, JournalEventKind.STEP_FAILED, str(step.step_id), str(exc)
                    )
                    if saga.pivot_done:
                        self._seal(saga, SagaStatus.FAILED, str(exc))
                    else:
                        self._enter_compensation(saga, str(exc))
                    return

    # ------------------------------------------------------------------
    # Generic lookups
    # ------------------------------------------------------------------

    def _require_saga(self, saga_id: SagaId) -> _SagaState:
        """Resolve a registered saga or raise the contracted unknown-saga error."""
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError(f"saga {saga_id!r} is not registered")
        return saga

    def _plan_for(self, saga: _SagaState) -> SagaPlan:
        """Resolve the registered plan for a saga."""
        return self._plans[saga.plan_id]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:23:41Z
# LAST_CHANGED: 2026-11-19T22:24:20Z
# CHANGES:
# - [2026-11-19T21:37:15Z] [kind:new] [Lines: 1-2, 5-1301, 1305-1306, 1308, 1316-1430] Delta: Define saga statuses, step kinds, DAG plan records, payload/batch records, domain errors, and the full coordinator engine with planning, admission, execution, compensation, expiry, recovery, and batching. | Why: Contract-complete saga coordinator implementation and domain model.
# - [2026-11-19T22:24:20Z] [kind:fix] [Lines: 1302-1304, 1307, 1309-1315] [Scope: advance_tick,_expire_saga,_cascade_abort,abort_saga] Delta: Expiry and abort now cascade-abort downstream dependents immediately, including when the aborting saga is still in COMPENSATING rather than already terminal. | Why: Resolve lease/deadline expiry cascade omission for queued dependents.
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
"""Concrete distributed saga coordinator wiring escrow, inventory, and journal."""

from __future__ import annotations

from typing import Any, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, get_singleton, singleton

from . import audit_journal, saga_coord


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    def __init__(self) -> None:
        super().__init__()

    def _record_event(self, saga: Any, kind: audit_journal.JournalEventKind, step_id: str, detail: str) -> None:
        """Append a durable journal event for the saga's current epoch stream."""
        journal = get_singleton(audit_journal.AuditJournal)
        event_id = self._next_event_id(saga)
        try:
            journal.append_event(self._stream(saga), event_id, kind, step_id, detail)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc))

    def _record_terminal(self, saga: Any, detail: str) -> None:
        """Seal the saga's current epoch stream as terminal."""
        journal = get_singleton(audit_journal.AuditJournal)
        event_id = self._next_event_id(saga)
        try:
            journal.mark_terminal(self._stream(saga), event_id, detail)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc))

    def _read_events(
        self, saga_id: saga_coord.SagaId, epoch: int
    ) -> Tuple[audit_journal.JournalEvent, ...]:
        """Read durable events for one saga epoch stream."""
        journal = get_singleton(audit_journal.AuditJournal)
        try:
            return journal.read_saga_events(self._stream_for(saga_id, epoch))
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc))

    def _stream(self, saga: Any) -> str:
        """Return the journal stream identifier for a saga's current epoch."""
        return self._stream_for(saga.saga_id, saga.journal_epoch)

    def _stream_for(self, saga_id: saga_coord.SagaId, epoch: int) -> str:
        """Return the journal stream identifier for a saga epoch."""
        if epoch == 0:
            return str(saga_id)
        return f"{saga_id}@{epoch}"

    def _next_event_id(self, saga: Any) -> audit_journal.EventId:
        """Allocate the next idempotency identifier for a saga event."""
        saga.event_seq += 1
        return audit_journal.EventId(f"{saga.saga_id}:{saga.journal_epoch}:{saga.event_seq}")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:47:58Z
# LAST_CHANGED: 2026-11-19T21:37:21Z
# CHANGES:
# - [2026-11-19T21:37:21Z] [kind:new] [Lines: 1-2, 5, 7-63] Delta: Concrete singleton coordinator wiring audit journal epochs, event idempotency, terminal sealing, and IO error translation to coordinator failures. | Why: Realize the implementation contract over the coordinator engine.
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:47:58Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:47:35Z
# --- END AUTOFAB METADATA ---

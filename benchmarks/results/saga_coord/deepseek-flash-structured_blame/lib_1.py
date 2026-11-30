# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_200945_deepseek-flash_saga_coord
# Timestamp: 2026-11-19T20:09:45.865846+00:00
# Benchmark Task: saga_coord
# Model: deepseek-flash (Tier 2)
# Methodology: autofab
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 254,377
#   Cached Inbound Tokens:   11,527,936
#   Outbound Tokens:         213,883
#   Total Tokens:            11,996,196
#   Financial Cost ($USD):   $0.2011
#   Wall Clock Duration:     835.78s
#   Step Latencies (s):      [326.5, 118.0, 495.8, 157.6, 94.2, 52.1, 41.6, 10.1, 10.0]
#   Role Execution Rounds:   coverage: 1, lib: 2, qa: 2, test: 2, test_spec_qa: 2 (Total: 9)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       80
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
        """Read all recorded events for a saga in ascending sequence order."""
        ...

    @operation
    def mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        """Seal a saga as terminal idempotently."""
        ...

    @test_only
    @operation
    def event_count(self, saga_id: str) -> int:
        """Return number of events recorded for a saga."""
        ...

    @test_only
    @operation
    def is_terminal(self, saga_id: str) -> bool:
        """Return True when a saga has been sealed terminal."""
        ...

    @test_only
    @operation
    def event_exists(self, saga_id: str, event_id: EventId) -> bool:
        """Return True when an event id has been recorded for a saga."""
        ...

    @test_only
    @operation
    def is_writable(self) -> bool:
        """Return True when journal storage is writable."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T20:09:55Z
# LAST_CHANGED: 2026-11-19T20:17:43Z
# CHANGES:
# - [2026-11-19T20:17:43Z] [kind:new] [Lines: 3-5, 7-105] Delta: Implement audit journal protocol: EventId, JournalEventKind, immutable JournalEvent, contract errors, and AuditJournal service operations. | Why: Formalize low/audit_journal.pyi interface for the system-tier append-only idempotent event log.
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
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
    """Raised when a quantity, ttl, or extension is not positive."""


@data_type
class DuplicateLeaseError(InventoryLockError):
    """Raised when reserving with an already-registered lease id."""


@data_type
class OutOfStockError(InventoryLockError):
    """Raised when available stock for a SKU is below the requested quantity."""


@data_type
class UnknownLeaseError(InventoryLockError):
    """Raised when referencing an unregistered lease id."""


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
        """Return available stock units for a SKU."""
        ...

    @test_only
    @operation
    def lease_exists(self, lease_id: LeaseId) -> bool:
        """Return True when a lease id is registered."""
        ...

    @test_only
    @operation
    def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        """Return current lease status for a lease id, or None when unknown."""
        ...

    @test_only
    @operation
    def lease_quantity(self, lease_id: LeaseId) -> int:
        """Return reserved quantity for a lease id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def lease_ttl(self, lease_id: LeaseId) -> int:
        """Return remaining ttl ticks for a lease id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def is_healthy(self) -> bool:
        """Return True when sharded lock acquisition is healthy."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T20:09:55Z
# LAST_CHANGED: 2026-11-19T20:17:50Z
# CHANGES:
# - [2026-11-19T20:17:50Z] [kind:new] [Lines: 3-5, 7-140] Delta: Implement inventory lock protocol: SKU/lease ids, LeaseStatus, immutable LeaseRecord, contract errors, and InventoryLock reservation operations. | Why: Formalize low/inventory_lock.pyi sharded SKU reservation interface.
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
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
    """Raised when placing a hold with an already-registered hold id."""


@data_type
class InsufficientFundsError(LedgerVaultError):
    """Raised when available balance is insufficient for the requested hold."""


@data_type
class UnknownHoldError(LedgerVaultError):
    """Raised when referencing an unregistered hold id."""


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
        """Return available balance for an account and currency."""
        ...

    @test_only
    @operation
    def hold_exists(self, hold_id: HoldId) -> bool:
        """Return True when a hold id is registered."""
        ...

    @test_only
    @operation
    def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        """Return current hold status for a hold id, or None when unknown."""
        ...

    @test_only
    @operation
    def held_amount(self, hold_id: HoldId) -> int:
        """Return held amount for a hold id, or 0 when unknown."""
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
# LAST_CLEANED: 2026-11-19T20:09:55Z
# LAST_CHANGED: 2026-11-19T20:17:54Z
# CHANGES:
# - [2026-11-19T20:17:54Z] [kind:new] [Lines: 3-5, 7-142] Delta: Implement ledger vault protocol: account/currency/hold ids, HoldStatus, immutable HoldRecord, contract errors, and LedgerVault escrow operations. | Why: Formalize low/ledger_vault.pyi multi-currency escrow interface.
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, NewType, Optional, Sequence, Set, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier, get_singleton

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
    """Domain payload supplying accounts, currencies, amounts, SKUs, quantities, and lease TTLs."""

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
    """Raised when registering a plan id that is already registered."""


@data_type
class InvalidPlanError(SagaCoordError):
    """Raised when a saga plan violates DAG, dependency, retry, pivot, or compensation rules."""


@data_type
class UnknownPlanError(SagaCoordError):
    """Raised when referencing an unregistered plan id."""


@data_type
class DuplicateSagaError(SagaCoordError):
    """Raised when starting a saga id already bound to a different idempotency key."""


@data_type
class IdempotencyConflictError(SagaCoordError):
    """Raised when an idempotency key is reused with a different saga, plan, or payload."""


@data_type
class UnknownSagaError(SagaCoordError):
    """Raised when referencing an unregistered saga id."""


@data_type
class InvalidPayloadError(SagaCoordError):
    """Raised when a saga payload, override, or extra retries parameter is invalid."""


@data_type
class InvalidBatchError(SagaCoordError):
    """Raised when a saga batch is empty or contains duplicate saga or idempotency entries."""


@data_type
class QuotaExceededError(SagaCoordError):
    """Raised when starting a saga or batch would exceed the per-account saga limit."""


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
    """Raised when cross-saga dependencies are unknown, self-referential, cyclic, or terminal."""


@data_type
class InvalidTickError(SagaCoordError):
    """Raised when advancing logical time by a non-positive delta or setting a past deadline."""


@data_type
class SagaTerminalError(SagaCoordError):
    """Raised when stepping, running, or aborting a saga that is already terminal."""


@data_type
class CoordinatorIOException(Exception):
    """Operational exception raised when an unrecoverable persistence or service I/O failure occurs."""


_TERMINAL_STATUSES: Tuple[SagaStatus, ...] = (
    SagaStatus.COMPLETED,
    SagaStatus.COMPENSATED,
    SagaStatus.FAILED,
)

_ACTIVE_STATUSES: Tuple[SagaStatus, ...] = (
    SagaStatus.PENDING,
    SagaStatus.RUNNING,
    SagaStatus.COMPENSATING,
)

_COMPENSATION_FOR_ACTION: Dict[StepKind, CompensationKind] = {
    StepKind.HOLD_FUNDS: CompensationKind.RELEASE_HOLD,
    StepKind.CAPTURE_FUNDS: CompensationKind.REFUND_HOLD,
    StepKind.RESERVE_STOCK: CompensationKind.RELEASE_STOCK,
    StepKind.RENEW_LEASE: CompensationKind.NONE,
    StepKind.COMMIT_STOCK: CompensationKind.NONE,
    StepKind.NOOP: CompensationKind.NONE,
}

_TARGETED_ACTIONS: Tuple[StepKind, ...] = (
    StepKind.CAPTURE_FUNDS,
    StepKind.RENEW_LEASE,
    StepKind.COMMIT_STOCK,
)


def _is_operational(exc: BaseException) -> bool:
    if isinstance(exc, ledger_vault.VaultUnavailableException):
        return True
    return isinstance(exc, inventory_lock.LockTimeoutException)


def _dependency_closure(plan: SagaPlan, step_id: StepId) -> Set[StepId]:
    by_id = {step.step_id: step for step in plan.steps}
    seen: Set[StepId] = set()
    stack: List[StepId] = [step_id]
    while len(stack) > 0:
        current = stack.pop()
        step = by_id.get(current)
        if step is None:
            continue
        for dependency in step.depends_on:
            if dependency not in seen:
                seen.add(dependency)
                stack.append(dependency)
    return seen


class _SagaState:
    """Mutable internal saga bookkeeping."""

    def __init__(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on_sagas: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
        order: int,
    ) -> None:
        self.saga_id = saga_id
        self.plan_id = plan_id
        self.idempotency_key = idempotency_key
        self.payload = payload
        self.priority = priority
        self.depends_on_sagas = depends_on_sagas
        self.isolation = isolation
        self.deadline_tick = deadline_tick
        self.order = order
        self.status = SagaStatus.QUEUED
        self.completed: List[StepId] = []
        self.compensated: List[StepId] = []
        self.resolved: Set[StepId] = set()
        self.leases: Dict[StepId, int] = {}
        self.pivot_completed = False
        self.epoch = 0
        self.event_seq = 0
        self.extra_retries = 0
        self.sealed = False


@poly_type
class SagaCoordinator(InTier[SystemTier]):
    """Distributed saga coordinator in the system tier."""

    def __init__(self) -> None:
        self._plans: Dict[PlanId, SagaPlan] = {}
        self._sagas: Dict[SagaId, _SagaState] = {}
        self._idempotency: Dict[IdempotencyKey, Tuple[SagaId, PlanId, SagaPayload]] = {}
        self._locks: Dict[str, SagaId] = {}
        self._order = 0
        self._tick = 0
        self._max_active = 2**31 - 1
        self._max_per_account = 2**31 - 1

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def _validate_plan(self, plan: SagaPlan) -> None:
        if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
            raise InvalidPlanError("plan must define steps and a non-negative retry budget")
        identifiers: List[StepId] = []
        for step in plan.steps:
            identifiers.append(step.step_id)
        if len(set(identifiers)) != len(identifiers):
            raise InvalidPlanError("plan contains duplicate step identifiers")
        by_id = {step.step_id: step for step in plan.steps}
        identifiers_set = set(identifiers)
        for step in plan.steps:
            if step.step_id in step.depends_on:
                raise InvalidPlanError("plan step may not depend on itself")
            for dependency in step.depends_on:
                if dependency not in identifiers_set:
                    raise InvalidPlanError("plan step references an unknown dependency")
        if self._has_cycle(plan, by_id):
            raise InvalidPlanError("plan dependencies contain a cycle")
        rank = {
            StepRole.COMPENSATABLE: 0,
            StepRole.PIVOT: 1,
            StepRole.RETRIABLE: 1,
        }
        for step in plan.steps:
            for dependency in step.depends_on:
                if rank[by_id[dependency].role] > rank[step.role]:
                    raise InvalidPlanError("compensatable step may not follow a pivot or retriable step")
        pivot_ids = [step.step_id for step in plan.steps if step.role == StepRole.PIVOT]
        for pivot in pivot_ids:
            closure = _dependency_closure(plan, pivot)
            for other in pivot_ids:
                if other != pivot and other in closure:
                    raise InvalidPlanError("multiple pivot steps appear on the same path")
        for step in plan.steps:
            if step.role in (StepRole.PIVOT, StepRole.RETRIABLE):
                if step.compensation != CompensationKind.NONE:
                    raise InvalidPlanError("pivot and retriable steps may not declare compensations")
            expected = _COMPENSATION_FOR_ACTION[step.action]
            if step.compensation != CompensationKind.NONE and step.compensation != expected:
                raise InvalidPlanError("action and compensation kinds are incompatible")
            if step.action in _TARGETED_ACTIONS:
                if step.target_step is None:
                    raise InvalidPlanError("action requires a target step")
                if step.target_step not in identifiers_set:
                    raise InvalidPlanError("action target references an unknown step")
                target_action = by_id[step.target_step].action
                if step.action == StepKind.CAPTURE_FUNDS:
                    if target_action != StepKind.HOLD_FUNDS:
                        raise InvalidPlanError("capture action must target a hold action")
                else:
                    if target_action != StepKind.RESERVE_STOCK:
                        raise InvalidPlanError("lease action must target a stock reservation")
            else:
                if step.target_step is not None:
                    raise InvalidPlanError("action may not declare a target step")

    def _has_cycle(self, plan: SagaPlan, by_id: Dict[StepId, SagaStepDef]) -> bool:
        colors: Dict[StepId, int] = {}

        def visit(node: StepId) -> bool:
            colors[node] = 1
            for dependency in by_id[node].depends_on:
                color = colors.get(dependency, 0)
                if color == 1:
                    return True
                if color == 0 and visit(dependency):
                    return True
            colors[node] = 2
            return False

        for step in plan.steps:
            if colors.get(step.step_id, 0) == 0:
                if visit(step.step_id):
                    return True
        return False

    def _validate_payload(self, payload: SagaPayload) -> None:
        if not payload.account_id or not payload.currency or not payload.sku:
            raise InvalidPayloadError("payload identifiers must not be empty")
        if payload.amount <= 0 or payload.quantity <= 0 or payload.ttl_ticks <= 0:
            raise InvalidPayloadError("payload numeric fields must be positive")
        seen: Set[StepId] = set()
        for override in payload.step_overrides:
            if not override.step_id:
                raise InvalidPayloadError("override step identifier must not be empty")
            if not override.account_id or not override.currency or not override.sku:
                raise InvalidPayloadError("override identifiers must not be empty")
            if override.amount <= 0 or override.quantity <= 0:
                raise InvalidPayloadError("override numeric fields must be positive")
            if override.step_id in seen:
                raise InvalidPayloadError("duplicate override step identifier")
            seen.add(override.step_id)

    def _validate_saga_dependency(self, saga_id: SagaId, depends_on_sagas: Tuple[SagaId, ...]) -> None:
        for dependency in depends_on_sagas:
            if dependency == saga_id:
                raise InvalidSagaDependencyError("saga may not depend on itself")
            state = self._sagas.get(dependency)
            if state is None:
                raise InvalidSagaDependencyError("saga dependency is not registered")
            if state.status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                raise InvalidSagaDependencyError("saga dependency is already terminal")

    def _resource_keys(self, payload: SagaPayload) -> Tuple[str, ...]:
        keys: Set[str] = set()
        keys.add(f"account:{payload.account_id}:{payload.currency}")
        keys.add(f"sku:{payload.sku}")
        for override in payload.step_overrides:
            keys.add(f"account:{override.account_id}:{override.currency}")
            keys.add(f"sku:{override.sku}")
        return tuple(sorted(keys))

    def _override_for(self, saga: _SagaState, step_id: StepId) -> Optional[StepResourceOverride]:
        for override in saga.payload.step_overrides:
            if override.step_id == step_id:
                return override
        return None

    # ------------------------------------------------------------------
    # Admission scheduling
    # ------------------------------------------------------------------

    def _active(self) -> List[_SagaState]:
        active: List[_SagaState] = []
        for state in self._sagas.values():
            if state.status in _ACTIVE_STATUSES:
                active.append(state)
        return active

    def _has_capacity(self) -> bool:
        return len(self._active()) < self._max_active

    def _dependencies_complete(self, saga: _SagaState) -> bool:
        for dependency in saga.depends_on_sagas:
            state = self._sagas.get(dependency)
            if state is None or state.status != SagaStatus.COMPLETED:
                return False
        return True

    def _locks_available(self, saga: _SagaState) -> bool:
        if saga.isolation != IsolationLevel.SERIALIZABLE:
            return True
        for key in self._resource_keys(saga.payload):
            if key in self._locks:
                return False
        return True

    def _can_admit(self, saga: _SagaState) -> bool:
        return self._has_capacity() and self._dependencies_complete(saga) and self._locks_available(saga)

    def _lock_resources(self, saga: _SagaState) -> None:
        if saga.isolation != IsolationLevel.SERIALIZABLE:
            return
        for key in self._resource_keys(saga.payload):
            self._locks[key] = saga.saga_id

    def _release_locks(self, saga: _SagaState) -> None:
        if saga.isolation != IsolationLevel.SERIALIZABLE:
            return
        for key in self._resource_keys(saga.payload):
            if self._locks.get(key) == saga.saga_id:
                del self._locks[key]

    def _admit_queued(self) -> None:
        while self._has_capacity():
            queued: List[_SagaState] = []
            for state in self._sagas.values():
                if state.status == SagaStatus.QUEUED:
                    queued.append(state)
            queued.sort(key=lambda item: (-item.priority, item.order))
            admitted = False
            for state in queued:
                if not self._has_capacity():
                    break
                if self._can_admit(state):
                    state.status = SagaStatus.PENDING
                    self._lock_resources(state)
                    admitted = True
            if not admitted:
                break

    # ------------------------------------------------------------------
    # Journal integration
    # ------------------------------------------------------------------

    def _journal_stream(self, saga: _SagaState) -> str:
        if saga.epoch == 0:
            return str(saga.saga_id)
        return f"{saga.saga_id}#epoch{saga.epoch}"

    def _append(
        self,
        saga: _SagaState,
        kind: audit_journal.JournalEventKind,
        step_id: str,
        detail: str,
    ) -> None:
        saga.event_seq += 1
        stream = self._journal_stream(saga)
        event_id = audit_journal.EventId(f"{stream}:{saga.event_seq}")
        journal = get_singleton(audit_journal.AuditJournal)
        try:
            journal.append_event(stream, event_id, kind, step_id, detail)
        except audit_journal.JournalIOException as exc:
            raise CoordinatorIOException(str(exc))

    def _seal(self, saga: _SagaState, status: SagaStatus) -> None:
        if saga.status in _TERMINAL_STATUSES:
            return
        saga.status = status
        self._release_locks(saga)
        if not saga.sealed:
            saga.sealed = True
            saga.event_seq += 1
            stream = self._journal_stream(saga)
            event_id = audit_journal.EventId(f"{stream}:{saga.event_seq}")
            journal = get_singleton(audit_journal.AuditJournal)
            try:
                journal.mark_terminal(stream, event_id, status.value)
            except audit_journal.JournalIOException as exc:
                raise CoordinatorIOException(str(exc))
        if status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
            self._cascade_abort(saga)
        self._admit_queued()

    def _cascade_abort(self, saga: _SagaState) -> None:
        dependents: List[_SagaState] = []
        for state in self._sagas.values():
            if saga.saga_id in state.depends_on_sagas and state.status not in _TERMINAL_STATUSES:
                dependents.append(state)
        dependents.sort(key=lambda item: str(item.saga_id))
        for dependent in dependents:
            if dependent.status in _TERMINAL_STATUSES:
                continue
            if dependent.status == SagaStatus.QUEUED:
                self._seal(dependent, SagaStatus.COMPENSATED)
                continue
            self._append(
                dependent,
                audit_journal.JournalEventKind.STEP_FAILED,
                "",
                "upstream dependency aborted",
            )
            if dependent.pivot_completed:
                self._seal(dependent, SagaStatus.FAILED)
                continue
            self._begin_compensation(dependent)
            if dependent.status not in _TERMINAL_STATUSES:
                self._cascade_abort(dependent)

    # ------------------------------------------------------------------
    # Compensation bookkeeping
    # ------------------------------------------------------------------

    def _plan_for(self, saga: _SagaState) -> SagaPlan:
        return self._plans[saga.plan_id]

    def _resolve_superseded(self, saga: _SagaState) -> None:
        plan = self._plan_for(saga)
        by_id = {step.step_id: step for step in plan.steps}
        completed = set(saga.completed)
        for step_id in saga.completed:
            if step_id in saga.resolved:
                continue
            step = by_id[step_id]
            superseded = False
            if step.compensation == CompensationKind.RELEASE_HOLD:
                for other_id in completed:
                    other = by_id[other_id]
                    if other.action == StepKind.CAPTURE_FUNDS and other.target_step == step_id:
                        superseded = True
                        break
            elif step.compensation == CompensationKind.RELEASE_STOCK:
                for other_id in completed:
                    other = by_id[other_id]
                    if other.action == StepKind.COMMIT_STOCK and other.target_step == step_id:
                        superseded = True
                        break
            if superseded:
                saga.resolved.add(step_id)

    def _has_uncompensated(self, saga: _SagaState) -> bool:
        self._resolve_superseded(saga)
        plan = self._plan_for(saga)
        by_id = {step.step_id: step for step in plan.steps}
        for step_id in saga.completed:
            step = by_id[step_id]
            if step.compensation != CompensationKind.NONE and step_id not in saga.resolved:
                return True
        return False

    def _next_compensation(self, saga: _SagaState) -> Optional[SagaStepDef]:
        plan = self._plan_for(saga)
        by_id = {step.step_id: step for step in plan.steps}
        candidates: List[SagaStepDef] = []
        for step_id in saga.completed:
            step = by_id[step_id]
            if step.compensation != CompensationKind.NONE and step_id not in saga.resolved:
                candidates.append(step)
        if len(candidates) == 0:
            return None
        unresolved = {step.step_id for step in candidates}
        eligible: List[SagaStepDef] = []
        for candidate in candidates:
            blocked = False
            for other_id in unresolved:
                if other_id == candidate.step_id:
                    continue
                if candidate.step_id in _dependency_closure(plan, other_id):
                    blocked = True
                    break
            if not blocked:
                eligible.append(candidate)
        if len(eligible) == 0:
            return None
        eligible.sort(key=lambda step: str(step.step_id), reverse=True)
        return eligible[0]

    # ------------------------------------------------------------------
    # Step execution
    # ------------------------------------------------------------------

    def _apply_action(self, saga: _SagaState, step: SagaStepDef) -> None:
        override = self._override_for(saga, step.step_id)
        account_id = override.account_id if override is not None else saga.payload.account_id
        currency = override.currency if override is not None else saga.payload.currency
        amount = override.amount if override is not None else saga.payload.amount
        sku = override.sku if override is not None else saga.payload.sku
        quantity = override.quantity if override is not None else saga.payload.quantity
        if step.action == StepKind.NOOP:
            return
        if step.action == StepKind.HOLD_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            hold_id = ledger_vault.HoldId(f"{saga.saga_id}:{step.step_id}")
            vault.hold(
                hold_id,
                ledger_vault.AccountId(account_id),
                ledger_vault.CurrencyCode(currency),
                amount,
            )
            return
        if step.action == StepKind.CAPTURE_FUNDS:
            assert step.target_step is not None
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.capture(ledger_vault.HoldId(f"{saga.saga_id}:{step.target_step}"))
            return
        if step.action == StepKind.RESERVE_STOCK:
            inventory = get_singleton(inventory_lock.InventoryLock)
            lease_id = inventory_lock.LeaseId(f"{saga.saga_id}:{step.step_id}")
            inventory.reserve(
                lease_id,
                inventory_lock.SkuId(sku),
                quantity,
                saga.payload.ttl_ticks,
            )
            return
        if step.action == StepKind.RENEW_LEASE:
            assert step.target_step is not None
            inventory = get_singleton(inventory_lock.InventoryLock)
            inventory.extend_lease(
                inventory_lock.LeaseId(f"{saga.saga_id}:{step.target_step}"),
                saga.payload.ttl_ticks,
            )
            return
        if step.action == StepKind.COMMIT_STOCK:
            assert step.target_step is not None
            inventory = get_singleton(inventory_lock.InventoryLock)
            inventory.commit(inventory_lock.LeaseId(f"{saga.saga_id}:{step.target_step}"))
            return

    def _apply_compensation(self, saga: _SagaState, step: SagaStepDef) -> None:
        if step.compensation == CompensationKind.NONE:
            return
        if step.compensation == CompensationKind.RELEASE_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.release(ledger_vault.HoldId(f"{saga.saga_id}:{step.step_id}"))
            return
        if step.compensation == CompensationKind.REFUND_HOLD:
            target = step.target_step if step.target_step is not None else step.step_id
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.refund(ledger_vault.HoldId(f"{saga.saga_id}:{target}"))
            return
        if step.compensation == CompensationKind.RELEASE_STOCK:
            inventory = get_singleton(inventory_lock.InventoryLock)
            inventory.release(inventory_lock.LeaseId(f"{saga.saga_id}:{step.step_id}"))
            return

    def _forward_attempt(self, saga: _SagaState, step: SagaStepDef) -> Optional[BaseException]:
        try:
            self._apply_action(saga, step)
        except PretenseSpecificationError as exc:
            return exc
        except (ledger_vault.VaultUnavailableException, inventory_lock.LockTimeoutException) as exc:
            return exc
        return None

    def _record_forward_success(self, saga: _SagaState, step: SagaStepDef) -> None:
        saga.completed.append(step.step_id)
        if step.action == StepKind.RESERVE_STOCK:
            saga.leases[step.step_id] = saga.payload.ttl_ticks
        elif step.action == StepKind.RENEW_LEASE and step.target_step is not None:
            saga.leases[step.target_step] = (
                saga.leases.get(step.target_step, 0) + saga.payload.ttl_ticks
            )
        elif step.action == StepKind.COMMIT_STOCK and step.target_step is not None:
            saga.leases.pop(step.target_step, None)
        if step.role == StepRole.PIVOT:
            saga.pivot_completed = True
        self._append(
            saga,
            audit_journal.JournalEventKind.STEP_COMPLETED,
            str(step.step_id),
            step.action.value,
        )

    def _run_forward_wave(self, saga: _SagaState) -> None:
        plan = self._plan_for(saga)
        completed = set(saga.completed)
        ready: List[SagaStepDef] = []
        for step in plan.steps:
            if step.step_id in completed:
                continue
            ready_flag = True
            for dependency in step.depends_on:
                if dependency not in completed:
                    ready_flag = False
                    break
            if ready_flag:
                ready.append(step)
        ready.sort(key=lambda step: str(step.step_id))
        if len(ready) == 0:
            if len(saga.completed) == len(plan.steps):
                self._seal(saga, SagaStatus.COMPLETED)
            return
        saga.status = SagaStatus.RUNNING
        for step in ready:
            error = self._forward_attempt(saga, step)
            if error is not None and (
                saga.pivot_completed
                and step.role == StepRole.RETRIABLE
                and _is_operational(error)
            ):
                for _attempt in range(plan.max_compensation_retries):
                    error = self._forward_attempt(saga, step)
                    if error is None:
                        break
                    if not _is_operational(error):
                        break
            if error is None:
                self._record_forward_success(saga, step)
                continue
            self._append(
                saga,
                audit_journal.JournalEventKind.STEP_FAILED,
                str(step.step_id),
                str(error),
            )
            if saga.pivot_completed:
                self._seal(saga, SagaStatus.FAILED)
            else:
                self._begin_compensation(saga)
            return
        if len(saga.completed) == len(plan.steps):
            self._seal(saga, SagaStatus.COMPLETED)

    def _begin_compensation(self, saga: _SagaState) -> None:
        if self._has_uncompensated(saga):
            saga.status = SagaStatus.COMPENSATING
        else:
            self._seal(saga, SagaStatus.COMPENSATED)

    def _compensate_attempt(self, saga: _SagaState, step: SagaStepDef) -> Optional[BaseException]:
        plan = self._plan_for(saga)
        budget = plan.max_compensation_retries + saga.extra_retries
        last_error: Optional[BaseException] = None
        for _attempt in range(budget + 1):
            try:
                self._apply_compensation(saga, step)
                return None
            except (ledger_vault.VaultUnavailableException, inventory_lock.LockTimeoutException) as exc:
                last_error = exc
            except PretenseSpecificationError as exc:
                return exc
        return last_error

    def _run_next_compensation(self, saga: _SagaState) -> None:
        self._resolve_superseded(saga)
        step = self._next_compensation(saga)
        if step is None:
            self._seal(saga, SagaStatus.COMPENSATED)
            return
        error = self._compensate_attempt(saga, step)
        if error is not None:
            self._append(
                saga,
                audit_journal.JournalEventKind.STEP_FAILED,
                str(step.step_id),
                str(error),
            )
            self._seal(saga, SagaStatus.FAILED)
            return
        saga.resolved.add(step.step_id)
        saga.compensated.append(step.step_id)
        self._append(
            saga,
            audit_journal.JournalEventKind.STEP_COMPENSATED,
            str(step.step_id),
            step.compensation.value,
        )
        self._resolve_superseded(saga)
        if not self._has_uncompensated(saga):
            self._seal(saga, SagaStatus.COMPENSATED)

    def _step(self, saga: _SagaState) -> SagaStatus:
        if saga.status == SagaStatus.COMPENSATING:
            self._run_next_compensation(saga)
        else:
            self._run_forward_wave(saga)
        self._admit_queued()
        return saga.status

    def _drive(self, saga: _SagaState) -> SagaStatus:
        if saga.status == SagaStatus.QUEUED:
            self._admit_queued()
            return saga.status
        previous = (len(saga.completed), len(saga.compensated), saga.status)
        while saga.status not in _TERMINAL_STATUSES:
            self._step(saga)
            current = (len(saga.completed), len(saga.compensated), saga.status)
            if current == previous:
                break
            previous = current
        return saga.status

    # ------------------------------------------------------------------
    # Public operations
    # ------------------------------------------------------------------

    @operation
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        if max_active_sagas <= 0 or max_per_account_sagas <= 0:
            raise InvalidSagaStateError("configured limits must be positive")
        self._max_active = max_active_sagas
        self._max_per_account = max_per_account_sagas
        self._admit_queued()

    @operation
    def register_saga_plan(self, plan: SagaPlan) -> None:
        if plan.plan_id in self._plans:
            raise DuplicatePlanError("plan is already registered")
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
        if plan_id not in self._plans:
            raise UnknownPlanError("plan is not registered")
        self._validate_payload(payload)
        bound = self._idempotency.get(idempotency_key)
        if bound is not None:
            if bound[0] != saga_id or bound[1] != plan_id or bound[2] != payload:
                raise IdempotencyConflictError("idempotency key is bound to a different saga")
            existing = self._sagas[saga_id]
            return existing.status
        existing_state = self._sagas.get(saga_id)
        if existing_state is not None:
            raise DuplicateSagaError("saga id is already bound to a different idempotency key")
        self._validate_saga_dependency(saga_id, depends_on_sagas)
        if deadline_tick is not None and deadline_tick <= self._tick:
            raise InvalidTickError("deadline must be later than the current tick")
        account_active = 0
        for state in self._sagas.values():
            if state.payload.account_id == payload.account_id and state.status in _ACTIVE_STATUSES:
                account_active += 1
        if account_active + 1 > self._max_per_account:
            raise QuotaExceededError("per-account saga limit would be exceeded")
        state = _SagaState(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on_sagas,
            isolation,
            deadline_tick,
            self._order,
        )
        self._append(state, audit_journal.JournalEventKind.SAGA_STARTED, "", str(plan_id))
        self._sagas[saga_id] = state
        self._idempotency[idempotency_key] = (saga_id, plan_id, payload)
        self._order += 1
        if self._can_admit(state):
            state.status = SagaStatus.PENDING
            self._lock_resources(state)
        self._admit_queued()
        return state.status

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError("saga is not registered")
        if saga.status == SagaStatus.QUEUED:
            raise SagaQueuedError("saga is still queued awaiting admission")
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError("saga is already terminal")
        return self._step(saga)

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError("saga is not registered")
        if saga.status == SagaStatus.QUEUED:
            raise SagaQueuedError("saga is still queued awaiting admission")
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError("saga is already terminal")
        return self._drive(saga)

    @operation
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError("saga is not registered")
        if saga.status in _TERMINAL_STATUSES:
            raise SagaTerminalError("saga is already terminal")
        if saga.pivot_completed:
            raise PivotReachedError("saga has already completed its pivot step")
        if saga.status == SagaStatus.QUEUED:
            self._seal(saga, SagaStatus.COMPENSATED)
            return saga.status
        self._append(
            saga,
            audit_journal.JournalEventKind.STEP_FAILED,
            "",
            "abort requested",
        )
        self._begin_compensation(saga)
        self._cascade_abort(saga)
        self._admit_queued()
        return saga.status

    @operation
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        if extra_retries <= 0:
            raise InvalidPayloadError("extra retries must be positive")
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError("saga is not registered")
        if saga.status != SagaStatus.FAILED:
            raise InvalidSagaStateError("only failed sagas may be requeued")
        if saga.pivot_completed:
            raise PivotReachedError("saga has already completed its pivot step")
        saga.epoch += 1
        saga.event_seq = 0
        saga.sealed = False
        saga.extra_retries += extra_retries
        if self._has_uncompensated(saga):
            saga.status = SagaStatus.COMPENSATING
        else:
            self._seal(saga, SagaStatus.COMPENSATED)
        self._admit_queued()
        return saga.status

    @operation
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        if ticks <= 0:
            raise InvalidTickError("tick advance must be positive")
        self._tick += ticks
        expired: List[SagaId] = []
        ordered = sorted(self._sagas.values(), key=lambda item: str(item.saga_id))
        for saga in ordered:
            if saga.status in _TERMINAL_STATUSES:
                continue
            deadline_hit = saga.deadline_tick is not None and self._tick >= saga.deadline_tick
            if saga.status == SagaStatus.QUEUED:
                if deadline_hit:
                    expired.append(saga.saga_id)
                    self._seal(saga, SagaStatus.COMPENSATED)
                continue
            lease_expired = False
            for lease_step in list(saga.leases.keys()):
                saga.leases[lease_step] -= ticks
                if saga.leases[lease_step] <= 0:
                    lease_expired = True
            if not deadline_hit and not lease_expired:
                continue
            expired.append(saga.saga_id)
            self._append(
                saga,
                audit_journal.JournalEventKind.STEP_FAILED,
                "",
                "deadline or lease expired",
            )
            if saga.pivot_completed:
                self._seal(saga, SagaStatus.FAILED)
                continue
            self._begin_compensation(saga)
            if saga.status not in _TERMINAL_STATUSES:
                self._cascade_abort(saga)
        self._admit_queued()
        return tuple(sorted(expired))

    @operation
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        saga = self._sagas.get(saga_id)
        if saga is None:
            raise UnknownSagaError("saga is not registered")
        if saga.status in _TERMINAL_STATUSES:
            return saga.status
        journal = get_singleton(audit_journal.AuditJournal)
        events: List[audit_journal.JournalEvent] = []
        try:
            for epoch in range(saga.epoch + 1):
                if epoch == 0:
                    stream = str(saga.saga_id)
                else:
                    stream = f"{saga_id}#epoch{epoch}"
                events.extend(journal.read_saga_events(stream))
        except audit_journal.JournalIOException as exc:
            raise CoordinatorIOException(str(exc))
        completed = set(saga.completed)
        for event in events:
            if event.kind != audit_journal.JournalEventKind.STEP_FAILED:
                continue
            if not event.step_id:
                continue
            if event.step_id not in completed:
                continue
            if event.step_id in saga.resolved:
                continue
            self._seal(saga, SagaStatus.FAILED)
            return saga.status
        plan = self._plan_for(saga)
        budget = plan.max_compensation_retries + saga.extra_retries
        for lease_step in sorted(saga.leases.keys(), key=lambda item: str(item)):
            inventory = get_singleton(inventory_lock.InventoryLock)
            renewed = False
            last_error: Optional[BaseException] = None
            for _attempt in range(budget + 1):
                try:
                    inventory.extend_lease(
                        inventory_lock.LeaseId(f"{saga_id}:{lease_step}"),
                        saga.payload.ttl_ticks,
                    )
                    renewed = True
                    break
                except inventory_lock.LockTimeoutException as exc:
                    last_error = exc
            if not renewed:
                saga.leases.pop(lease_step, None)
                self._append(
                    saga,
                    audit_journal.JournalEventKind.STEP_FAILED,
                    str(lease_step),
                    str(last_error),
                )
                if saga.pivot_completed:
                    self._seal(saga, SagaStatus.FAILED)
                    return saga.status
                self._begin_compensation(saga)
                return self._drive(saga)
            saga.leases[lease_step] += saga.payload.ttl_ticks
        return self._drive(saga)

    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        items = list(requests)
        if len(items) == 0:
            raise InvalidBatchError("batch must contain at least one item")
        saga_ids = [item.saga_id for item in items]
        keys = [item.idempotency_key for item in items]
        if len(set(saga_ids)) != len(saga_ids) or len(set(keys)) != len(keys):
            raise InvalidBatchError("batch contains duplicate saga or idempotency identifiers")
        for item in items:
            if item.plan_id not in self._plans:
                raise UnknownPlanError("plan is not registered")
        for item in items:
            self._validate_payload(item.payload)
        for item in items:
            bound = self._idempotency.get(item.idempotency_key)
            if bound is not None:
                if bound[0] != item.saga_id or bound[1] != item.plan_id or bound[2] != item.payload:
                    raise IdempotencyConflictError("idempotency key is bound to a different saga")
            existing = self._sagas.get(item.saga_id)
            if existing is not None and existing.idempotency_key != item.idempotency_key:
                raise DuplicateSagaError("saga id is already bound to a different idempotency key")
        batch_ids = set(saga_ids)
        for item in items:
            for dependency in item.depends_on_sagas:
                if dependency == item.saga_id:
                    raise InvalidSagaDependencyError("saga may not depend on itself")
                if dependency in self._sagas:
                    status = self._sagas[dependency].status
                    if status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                        raise InvalidSagaDependencyError("saga dependency is already terminal")
                elif dependency not in batch_ids:
                    raise InvalidSagaDependencyError("saga dependency is not registered")
        self._validate_batch_acyclic(items, batch_ids)
        for item in items:
            if item.deadline_tick is not None and item.deadline_tick <= self._tick:
                raise InvalidTickError("deadline must be later than the current tick")
        account_counts: Dict[str, int] = {}
        for state in self._sagas.values():
            if state.status in _ACTIVE_STATUSES:
                account = state.payload.account_id
                account_counts[account] = account_counts.get(account, 0) + 1
        for item in items:
            if item.saga_id in self._sagas:
                continue
            account = item.payload.account_id
            account_counts[account] = account_counts.get(account, 0) + 1
            if account_counts[account] > self._max_per_account:
                raise QuotaExceededError("per-account saga limit would be exceeded")
        new_states: List[_SagaState] = []
        for item in items:
            if item.saga_id in self._sagas:
                continue
            new_states.append(
                _SagaState(
                    item.saga_id,
                    item.plan_id,
                    item.idempotency_key,
                    item.payload,
                    item.priority,
                    item.depends_on_sagas,
                    item.isolation,
                    item.deadline_tick,
                    self._order + len(new_states),
                )
            )
        for state in new_states:
            self._append(
                state,
                audit_journal.JournalEventKind.SAGA_STARTED,
                "",
                str(state.plan_id),
            )
        for state in new_states:
            self._sagas[state.saga_id] = state
            self._idempotency[state.idempotency_key] = (
                state.saga_id,
                state.plan_id,
                state.payload,
            )
        self._order += len(new_states)
        self._admit_queued()
        return tuple(self._sagas[item.saga_id].status for item in items)

    def _validate_batch_acyclic(
        self,
        items: Sequence[SagaBatchItem],
        batch_ids: Set[SagaId],
    ) -> None:
        colors: Dict[SagaId, int] = {}

        def visit(saga_id: SagaId) -> None:
            colors[saga_id] = 1
            for item in items:
                if item.saga_id != saga_id:
                    continue
                for dependency in item.depends_on_sagas:
                    if dependency not in batch_ids:
                        continue
                    color = colors.get(dependency, 0)
                    if color == 1:
                        raise InvalidSagaDependencyError("batch dependencies contain a cycle")
                    if color == 0:
                        visit(dependency)
            colors[saga_id] = 2

        for item in items:
            if colors.get(item.saga_id, 0) == 0:
                visit(item.saga_id)

    @test_only
    @operation
    def saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        saga = self._sagas.get(saga_id)
        if saga is None:
            return None
        return saga.status

    @test_only
    @operation
    def completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        saga = self._sagas.get(saga_id)
        if saga is None:
            return ()
        return tuple(saga.completed)

    @test_only
    @operation
    def compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        saga = self._sagas.get(saga_id)
        if saga is None:
            return ()
        return tuple(saga.compensated)

    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[SagaId, ...]:
        active: List[SagaId] = []
        for saga in self._sagas.values():
            if saga.status in _ACTIVE_STATUSES:
                active.append(saga.saga_id)
        active.sort(key=str)
        return tuple(active)

    @test_only
    @operation
    def queued_saga_ids(self) -> Tuple[SagaId, ...]:
        queued: List[_SagaState] = []
        for saga in self._sagas.values():
            if saga.status == SagaStatus.QUEUED:
                queued.append(saga)
        queued.sort(key=lambda item: (-item.priority, item.order))
        return tuple(item.saga_id for item in queued)

    @test_only
    @operation
    def plan_exists(self, plan_id: PlanId) -> bool:
        return plan_id in self._plans

    @test_only
    @operation
    def current_tick(self) -> int:
        return self._tick

    @test_only
    @operation
    def locked_resources(self) -> Tuple[str, ...]:
        return tuple(sorted(self._locks.keys()))

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T20:22:32Z
# LAST_CHANGED: 2026-11-19T20:23:02Z
# CHANGES:
# - [2026-11-19T20:18:03Z] [kind:new] [Lines: 3-1088, 1092-1265] Delta: Implement saga coordinator: enums, DAG plan/step/payload records, contract errors, and full plan validation, admission queuing, forward waves, retries, compensation, ticks, recovery, and atomic batches. | Why: Realize low/saga_coord.pyi orchestration contracts including journaling and collaborator delegation.
# - [2026-11-19T20:23:02Z] [kind:fix] [Lines: 1089-1091] Delta: Recovery now drives remaining compensation to a terminal status after a lease renewal timeout instead of returning mid-flight COMPENSATING. | Why: Fix recover_saga postcondition divergence: lease-renewal step failure must settle COMPENSATED/FAILED.
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from support.lib.lifecycle import InTier, SystemTier, singleton

from . import saga_coord


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        super().configure_limits(max_active_sagas, max_per_account_sagas)

    def register_saga_plan(self, plan: saga_coord.SagaPlan) -> None:
        super().register_saga_plan(plan)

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

    def step_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        return super().step_saga(saga_id)

    def run_to_completion(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        return super().run_to_completion(saga_id)

    def abort_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        return super().abort_saga(saga_id)

    def requeue_failed_saga(
        self,
        saga_id: saga_coord.SagaId,
        extra_retries: int,
    ) -> saga_coord.SagaStatus:
        return super().requeue_failed_saga(saga_id, extra_retries)

    def advance_tick(self, ticks: int) -> Tuple[saga_coord.SagaId, ...]:
        return super().advance_tick(ticks)

    def recover_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        return super().recover_saga(saga_id)

    def submit_saga_batch(
        self,
        requests: Sequence[saga_coord.SagaBatchItem],
    ) -> Tuple[saga_coord.SagaStatus, ...]:
        return super().submit_saga_batch(requests)

    def saga_status(self, saga_id: saga_coord.SagaId) -> Optional[saga_coord.SagaStatus]:
        return super().saga_status(saga_id)

    def completed_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        return super().completed_steps(saga_id)

    def compensated_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        return super().compensated_steps(saga_id)

    def active_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        return super().active_saga_ids()

    def queued_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        return super().queued_saga_ids()

    def plan_exists(self, plan_id: saga_coord.PlanId) -> bool:
        return super().plan_exists(plan_id)

    def current_tick(self) -> int:
        return super().current_tick()

    def locked_resources(self) -> Tuple[str, ...]:
        return super().locked_resources()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T20:23:35Z
# LAST_CHANGED: 2026-11-19T20:18:07Z
# CHANGES:
# - [2026-11-19T20:18:07Z] [kind:new] [Lines: 3, 5-94] Delta: Implement system-tier SagaCoordinatorImpl singleton realising saga coordinator operations by delegating to the shared coordinator engine. | Why: Provide concrete @singleton lifecycle entry point for low/saga_coord_impl.pyi.
# COVERAGE_AUDIT: 2026-11-19T20:23:35Z
# QA_AUDIT: 2026-11-19T20:23:21Z
# --- END AUTOFAB METADATA ---

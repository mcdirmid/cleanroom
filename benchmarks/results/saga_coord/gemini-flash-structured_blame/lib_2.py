# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_041757_gemini-flash_saga_coord
# Timestamp: 2026-11-19T04:17:57.964127+00:00
# Benchmark Task: saga_coord
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,337,932
#   Cached Inbound Tokens:   6,190,623
#   Outbound Tokens:         144,356
#   Total Tokens:            7,672,911
#   Financial Cost ($USD):   $3.5539
#   Wall Clock Duration:     809.83s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 3, lib: 3, qa: 2, test: 3, test_spec_qa: 3 (Total: 14)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       22
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: audit_journal.py ===
"""Interface definitions for audit_journal."""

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
    """Immutable append-only audit journal entry.

    Args:
        event_id: Unique idempotency identifier for this event.
        saga_id: Saga identifier this event belongs to.
        seq: 1-based monotonic per-saga sequence number.
        kind: Event kind classification.
        step_id: Step identifier associated with the event, or empty string for saga-level events.
        detail: Descriptive status or diagnostic detail.
    """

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
# LAST_CLEANED: 2026-11-19T04:18:42Z
# LAST_CHANGED: 2026-11-19T04:23:33Z
# CHANGES:
# - [2026-11-19T04:23:33Z] [kind:new] [Lines: 1-2, 5-7, 9-116] Delta: Implement audit_journal interface types, errors, and AuditJournal protocol | Why: Initial interface realization from low/audit_journal.pyi
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
"""Interface definitions for inventory_lock."""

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
    """Immutable record describing a SKU reservation lease.

    Args:
        lease_id: Unique lease identifier.
        sku: Target SKU identifier.
        quantity: Positive reserved quantity.
        ttl_ticks: Positive remaining lease duration in ticks.
        status: Current lease lifecycle status.
    """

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
# LAST_CLEANED: 2026-11-19T04:18:42Z
# LAST_CHANGED: 2026-11-19T04:23:38Z
# CHANGES:
# - [2026-11-19T04:23:38Z] [kind:new] [Lines: 1-2, 5-7, 9-150] Delta: Implement inventory_lock interface types, errors, and InventoryLock protocol | Why: Initial interface realization from low/inventory_lock.pyi
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
"""Interface definitions for ledger_vault."""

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
    """Immutable record describing an escrow hold.

    Args:
        hold_id: Unique hold identifier.
        account_id: Account identifier owning the funds.
        currency: Currency code for the hold.
        amount: Positive held amount.
        status: Current hold lifecycle status.
    """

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
# LAST_CLEANED: 2026-11-19T04:18:42Z
# LAST_CHANGED: 2026-11-19T04:23:43Z
# CHANGES:
# - [2026-11-19T04:23:43Z] [kind:new] [Lines: 1-2, 5-7, 9-152] Delta: Implement ledger_vault interface types, errors, and LedgerVault protocol | Why: Initial interface realization from low/ledger_vault.pyi
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
"""Interface definitions for saga_coord."""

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


@data_type
@dataclass(frozen=True)
class SagaStepDef:
    """Definition of a single step node in a saga DAG plan.

    Args:
        step_id: Unique step identifier within the plan.
        depends_on: Prerequisite step identifiers that must complete before this step.
        action: Forward action kind for this step.
        compensation: Compensating action kind if rollback occurs after this step completes.
        target_step: Prerequisite step identifier whose created resource this step captures or commits, or None.
    """

    step_id: StepId
    depends_on: Tuple[StepId, ...]
    action: StepKind
    compensation: CompensationKind
    target_step: Optional[StepId] = None


@data_type
@dataclass(frozen=True)
class SagaPlan:
    """Validated DAG template for saga execution.

    Args:
        plan_id: Unique plan identifier.
        steps: Non-empty sequence of step definitions forming a DAG.
        max_compensation_retries: Non-negative maximum retry attempts per compensating step on transient faults.
    """

    plan_id: PlanId
    steps: Tuple[SagaStepDef, ...]
    max_compensation_retries: int = 1


@data_type
@dataclass(frozen=True)
class SagaPayload:
    """Domain payload supplying account, currency, amount, SKU, quantity, and lease TTL.

    Args:
        account_id: Non-empty customer account identifier.
        currency: Non-empty currency code.
        amount: Positive monetary amount.
        sku: Non-empty SKU identifier.
        quantity: Positive stock quantity.
        ttl_ticks: Positive reservation lease duration in ticks.
    """

    account_id: str
    currency: str
    amount: int
    sku: str
    quantity: int
    ttl_ticks: int


@data_type
@dataclass(frozen=True)
class SagaBatchItem:
    """Single saga submission item inside an atomic batch.

    Args:
        saga_id: Unique saga identifier.
        plan_id: Registered saga plan identifier.
        idempotency_key: Unique idempotency key for deduplication.
        payload: Domain payload for saga execution.
    """

    saga_id: SagaId
    plan_id: PlanId
    idempotency_key: IdempotencyKey
    payload: SagaPayload


@data_type
class SagaCoordError(PretenseSpecificationError):
    """Base contract error for saga coordinator operations."""


@data_type
class DuplicatePlanError(SagaCoordError):
    """Raised when registering a plan_id that is already registered."""


@data_type
class InvalidPlanError(SagaCoordError):
    """Raised when a saga plan violates DAG, dependency, retry, or compensation rules."""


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
    """Raised when a saga payload has empty identifiers or non-positive quantities."""


@data_type
class InvalidBatchError(SagaCoordError):
    """Raised when a saga batch is empty or contains duplicate saga_id or idempotency_key entries."""


@data_type
class SagaTerminalError(SagaCoordError):
    """Raised when stepping or running a saga that is already in a terminal state."""


@data_type
class CoordinatorIOException(Exception):
    """Operational exception raised when an unrecoverable persistence or service I/O failure occurs."""


@poly_type
class SagaCoordinator(InTier[SystemTier], Protocol):
    """Distributed saga coordinator in the system tier."""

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
    ) -> SagaStatus:
        """Start a saga instance idempotently."""
        ...

    @operation
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        ...

    @operation
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward steps and any required reverse-topological compensations until terminal."""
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
        """Atomically validate and start a batch of saga requests."""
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
        """Return tuple of non-terminal SagaIds in ascending order."""
        ...

    @test_only
    @operation
    def plan_exists(self, plan_id: PlanId) -> bool:
        """Return True when plan_id is registered."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:18:42Z
# LAST_CHANGED: 2026-11-19T04:23:48Z
# CHANGES:
# - [2026-11-19T04:23:48Z] [kind:new] [Lines: 1-2, 5-252] Delta: Implement saga_coord interface types, errors, and SagaCoordinator protocol | Why: Initial interface realization from low/saga_coord.pyi
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
"""Concrete distributed saga coordinator implementation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, get_singleton, singleton
from . import audit_journal, inventory_lock, ledger_vault, saga_coord

_TERMINAL_STATUSES = (
    saga_coord.SagaStatus.COMPLETED,
    saga_coord.SagaStatus.COMPENSATED,
    saga_coord.SagaStatus.FAILED,
)


@dataclass(frozen=True)
class _ValidatedPlan:
    """Internal validated DAG representation for a registered saga plan."""

    plan: saga_coord.SagaPlan
    step_map: Dict[saga_coord.StepId, saga_coord.SagaStepDef]
    topo_order: Tuple[saga_coord.StepId, ...]


@dataclass
class _SagaState:
    """Internal mutable execution state for a saga instance."""

    saga_id: saga_coord.SagaId
    plan_id: saga_coord.PlanId
    idempotency_key: saga_coord.IdempotencyKey
    payload: saga_coord.SagaPayload
    status: saga_coord.SagaStatus
    completed_steps: List[saga_coord.StepId] = field(default_factory=list)
    completed_set: Set[saga_coord.StepId] = field(default_factory=set)
    compensated_steps: List[saga_coord.StepId] = field(default_factory=list)
    compensated_set: Set[saga_coord.StepId] = field(default_factory=set)


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    def __init__(self) -> None:
        self._plans: Dict[saga_coord.PlanId, _ValidatedPlan] = {}
        self._sagas: Dict[saga_coord.SagaId, _SagaState] = {}
        self._idempotency_index: Dict[saga_coord.IdempotencyKey, saga_coord.SagaId] = {}

    @override
    @operation
    def register_saga_plan(self, plan: saga_coord.SagaPlan) -> None:
        """Validate and register a saga DAG plan."""
        if plan.plan_id in self._plans:
            raise saga_coord.DuplicatePlanError(f"Plan already registered: {plan.plan_id}")

        if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
            raise saga_coord.InvalidPlanError("Plan must contain steps and non-negative compensation retries")

        step_map: Dict[saga_coord.StepId, saga_coord.SagaStepDef] = {}
        for step in plan.steps:
            if step.step_id in step_map:
                raise saga_coord.InvalidPlanError(f"Duplicate step_id: {step.step_id}")
            step_map[step.step_id] = step

        for step in plan.steps:
            for dep in step.depends_on:
                if dep not in step_map:
                    raise saga_coord.InvalidPlanError(f"Unknown dependency {dep} in step {step.step_id}")

        # Build canonical lexicographical topological order and detect cycles.
        in_degree: Dict[saga_coord.StepId, int] = {}
        dependents: Dict[saga_coord.StepId, List[saga_coord.StepId]] = {sid: [] for sid in step_map}
        for step in plan.steps:
            unique_deps = set(step.depends_on)
            in_degree[step.step_id] = len(unique_deps)
            for dep in unique_deps:
                dependents[dep].append(step.step_id)

        ready = sorted(sid for sid, deg in in_degree.items() if deg == 0)
        topo_order: List[saga_coord.StepId] = []
        while ready:
            current = ready.pop(0)
            topo_order.append(current)
            for nxt in dependents[current]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    ready.append(nxt)
            ready.sort()

        if len(topo_order) != len(step_map):
            raise saga_coord.InvalidPlanError("Saga plan contains cyclic dependencies")

        # Compute transitive ancestor sets in topological order for target_step validation.
        ancestors: Dict[saga_coord.StepId, Set[saga_coord.StepId]] = {}
        for sid in topo_order:
            anc: Set[saga_coord.StepId] = set()
            for dep in step_map[sid].depends_on:
                anc.add(dep)
                anc.update(ancestors[dep])
            ancestors[sid] = anc

        for step in plan.steps:
            self._validate_step_pairing(step, step_map, ancestors[step.step_id])

        self._plans[plan.plan_id] = _ValidatedPlan(
            plan=plan,
            step_map=step_map,
            topo_order=tuple(topo_order),
        )

    @override
    @operation
    def start_saga(
        self,
        saga_id: saga_coord.SagaId,
        plan_id: saga_coord.PlanId,
        idempotency_key: saga_coord.IdempotencyKey,
        payload: saga_coord.SagaPayload,
    ) -> saga_coord.SagaStatus:
        """Start a saga instance idempotently and record SAGA_STARTED in AuditJournal."""
        if plan_id not in self._plans:
            raise saga_coord.UnknownPlanError(f"Unknown plan_id: {plan_id}")

        self._validate_payload(payload)

        if idempotency_key in self._idempotency_index:
            existing_saga_id = self._idempotency_index[idempotency_key]
            existing = self._sagas[existing_saga_id]
            if existing_saga_id != saga_id or existing.plan_id != plan_id or existing.payload != payload:
                raise saga_coord.IdempotencyConflictError(
                    f"Idempotency key {idempotency_key} conflicts with existing saga"
                )
            return existing.status

        if saga_id in self._sagas:
            raise saga_coord.DuplicateSagaError(
                f"Saga {saga_id} already registered with a different idempotency key"
            )

        journal = get_singleton(audit_journal.AuditJournal)
        self._append_journal_event(
            journal,
            saga_id,
            audit_journal.EventId(f"{saga_id}:start"),
            audit_journal.JournalEventKind.SAGA_STARTED,
            "",
            f"plan={plan_id}",
        )

        self._sagas[saga_id] = _SagaState(
            saga_id=saga_id,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            status=saga_coord.SagaStatus.PENDING,
        )
        self._idempotency_index[idempotency_key] = saga_id
        return saga_coord.SagaStatus.PENDING

    @override
    @operation
    def step_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Execute one deterministic forward wave or reverse-topological compensation step."""
        saga = self._require_active_saga(saga_id)
        validated_plan = self._plans[saga.plan_id]
        journal = get_singleton(audit_journal.AuditJournal)

        if saga.status in (saga_coord.SagaStatus.PENDING, saga_coord.SagaStatus.RUNNING):
            return self._execute_forward_wave(saga, validated_plan, journal)

        return self._execute_next_compensation(saga, validated_plan, journal)

    @override
    @operation
    def run_to_completion(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Advance forward execution and any triggered compensations to a terminal status."""
        saga = self._require_active_saga(saga_id)
        while saga.status not in _TERMINAL_STATUSES:
            self.step_saga(saga_id)
        return saga.status

    @override
    @operation
    def recover_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Reconcile saga state from AuditJournal and drive to a consistent status."""
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga_id: {saga_id}")

        saga = self._sagas[saga_id]
        validated_plan = self._plans[saga.plan_id]
        journal = get_singleton(audit_journal.AuditJournal)
        events = self._read_journal_events(journal, saga_id)

        completed: List[saga_coord.StepId] = []
        completed_set: Set[saga_coord.StepId] = set()
        compensated: List[saga_coord.StepId] = []
        compensated_set: Set[saga_coord.StepId] = set()
        forward_failed: List[saga_coord.StepId] = []
        comp_failed: List[saga_coord.StepId] = []
        terminated_event: Optional[audit_journal.JournalEvent] = None

        for event in events:
            step_id = saga_coord.StepId(event.step_id)
            if event.kind == audit_journal.JournalEventKind.STEP_COMPLETED:
                if step_id not in completed_set:
                    completed.append(step_id)
                    completed_set.add(step_id)
            elif event.kind == audit_journal.JournalEventKind.STEP_COMPENSATED:
                if step_id not in compensated_set:
                    compensated.append(step_id)
                    compensated_set.add(step_id)
            elif event.kind == audit_journal.JournalEventKind.STEP_FAILED:
                if step_id in completed_set:
                    comp_failed.append(step_id)
                else:
                    forward_failed.append(step_id)
            elif event.kind == audit_journal.JournalEventKind.SAGA_TERMINATED:
                terminated_event = event

        saga.completed_steps = completed
        saga.completed_set = completed_set
        saga.compensated_steps = compensated
        saga.compensated_set = compensated_set

        if terminated_event is not None:
            detail_lower = terminated_event.detail.lower()
            if comp_failed or "failed" in detail_lower:
                saga.status = saga_coord.SagaStatus.FAILED
            elif forward_failed or compensated or "compensated" in detail_lower:
                saga.status = saga_coord.SagaStatus.COMPENSATED
            else:
                saga.status = saga_coord.SagaStatus.COMPLETED
            return saga.status

        if comp_failed:
            self._mark_journal_terminal(
                journal,
                saga_id,
                audit_journal.EventId(f"{saga_id}:terminal"),
                "failed",
            )
            saga.status = saga_coord.SagaStatus.FAILED
            return saga.status

        if forward_failed or saga.status == saga_coord.SagaStatus.COMPENSATING:
            saga.status = saga_coord.SagaStatus.COMPENSATING
            return self.run_to_completion(saga_id)

        if len(saga.completed_set) == len(validated_plan.plan.steps):
            self._mark_journal_terminal(
                journal,
                saga_id,
                audit_journal.EventId(f"{saga_id}:terminal"),
                "completed",
            )
            saga.status = saga_coord.SagaStatus.COMPLETED
            return saga.status

        # Extend active uncommitted stock leases before resuming forward execution.
        if not self._extend_active_leases(saga, validated_plan):
            saga.status = saga_coord.SagaStatus.COMPENSATING
            return self.run_to_completion(saga_id)

        if saga.completed_set:
            saga.status = saga_coord.SagaStatus.RUNNING
        else:
            saga.status = saga_coord.SagaStatus.PENDING
        return self.run_to_completion(saga_id)

    @override
    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[saga_coord.SagaBatchItem],
    ) -> Tuple[saga_coord.SagaStatus, ...]:
        """Atomically validate and start a batch of saga requests."""
        if len(requests) == 0:
            raise saga_coord.InvalidBatchError("Batch request sequence must not be empty")

        seen_sagas: Set[saga_coord.SagaId] = set()
        seen_keys: Set[saga_coord.IdempotencyKey] = set()
        for item in requests:
            if item.saga_id in seen_sagas or item.idempotency_key in seen_keys:
                raise saga_coord.InvalidBatchError("Batch contains duplicate saga_id or idempotency_key")
            seen_sagas.add(item.saga_id)
            seen_keys.add(item.idempotency_key)

        statuses_or_new: List[Tuple[bool, saga_coord.SagaBatchItem]] = []
        for item in requests:
            if item.plan_id not in self._plans:
                raise saga_coord.UnknownPlanError(f"Unknown plan_id: {item.plan_id}")
            self._validate_payload(item.payload)

            if item.idempotency_key in self._idempotency_index:
                existing_saga_id = self._idempotency_index[item.idempotency_key]
                existing = self._sagas[existing_saga_id]
                if (
                    existing_saga_id != item.saga_id
                    or existing.plan_id != item.plan_id
                    or existing.payload != item.payload
                ):
                    raise saga_coord.IdempotencyConflictError(
                        f"Idempotency key {item.idempotency_key} conflicts with existing saga"
                    )
                statuses_or_new.append((False, item))
            elif item.saga_id in self._sagas:
                raise saga_coord.DuplicateSagaError(
                    f"Saga {item.saga_id} already registered with a different idempotency key"
                )
            else:
                statuses_or_new.append((True, item))

        journal = get_singleton(audit_journal.AuditJournal)
        staged: List[_SagaState] = []
        results: List[saga_coord.SagaStatus] = []

        for is_new, item in statuses_or_new:
            if is_new:
                self._append_journal_event(
                    journal,
                    item.saga_id,
                    audit_journal.EventId(f"{item.saga_id}:start"),
                    audit_journal.JournalEventKind.SAGA_STARTED,
                    "",
                    f"plan={item.plan_id}",
                )
                staged.append(
                    _SagaState(
                        saga_id=item.saga_id,
                        plan_id=item.plan_id,
                        idempotency_key=item.idempotency_key,
                        payload=item.payload,
                        status=saga_coord.SagaStatus.PENDING,
                    )
                )
                results.append(saga_coord.SagaStatus.PENDING)
            else:
                results.append(self._sagas[item.saga_id].status)

        for new_saga in staged:
            self._sagas[new_saga.saga_id] = new_saga
            self._idempotency_index[new_saga.idempotency_key] = new_saga.saga_id

        return tuple(results)

    @override
    @test_only
    @operation
    def saga_status(self, saga_id: saga_coord.SagaId) -> Optional[saga_coord.SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        saga = self._sagas.get(saga_id)
        return None if saga is None else saga.status

    @override
    @test_only
    @operation
    def completed_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        saga = self._sagas.get(saga_id)
        return () if saga is None else tuple(saga.completed_steps)

    @override
    @test_only
    @operation
    def compensated_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        saga = self._sagas.get(saga_id)
        return () if saga is None else tuple(saga.compensated_steps)

    @override
    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of non-terminal SagaIds in ascending order."""
        return tuple(
            sorted(
                saga_id
                for saga_id, saga in self._sagas.items()
                if saga.status not in _TERMINAL_STATUSES
            )
        )

    @override
    @test_only
    @operation
    def plan_exists(self, plan_id: saga_coord.PlanId) -> bool:
        """Return True when plan_id is registered."""
        return plan_id in self._plans

    def _validate_step_pairing(
        self,
        step: saga_coord.SagaStepDef,
        step_map: Dict[saga_coord.StepId, saga_coord.SagaStepDef],
        step_ancestors: Set[saga_coord.StepId],
    ) -> None:
        if step.action == saga_coord.StepKind.HOLD_FUNDS:
            if step.target_step is not None or step.compensation not in (
                saga_coord.CompensationKind.RELEASE_HOLD,
                saga_coord.CompensationKind.NONE,
            ):
                raise saga_coord.InvalidPlanError(f"Invalid HOLD_FUNDS step configuration: {step.step_id}")
        elif step.action == saga_coord.StepKind.CAPTURE_FUNDS:
            if (
                step.target_step is None
                or step.target_step not in step_ancestors
                or step_map[step.target_step].action != saga_coord.StepKind.HOLD_FUNDS
                or step.compensation
                not in (
                    saga_coord.CompensationKind.REFUND_HOLD,
                    saga_coord.CompensationKind.NONE,
                )
            ):
                raise saga_coord.InvalidPlanError(f"Invalid CAPTURE_FUNDS step configuration: {step.step_id}")
        elif step.action == saga_coord.StepKind.RESERVE_STOCK:
            if step.target_step is not None or step.compensation not in (
                saga_coord.CompensationKind.RELEASE_STOCK,
                saga_coord.CompensationKind.NONE,
            ):
                raise saga_coord.InvalidPlanError(f"Invalid RESERVE_STOCK step configuration: {step.step_id}")
        elif step.action == saga_coord.StepKind.RENEW_LEASE:
            if (
                step.target_step is None
                or step.target_step not in step_ancestors
                or step_map[step.target_step].action != saga_coord.StepKind.RESERVE_STOCK
                or step.compensation != saga_coord.CompensationKind.NONE
            ):
                raise saga_coord.InvalidPlanError(f"Invalid RENEW_LEASE step configuration: {step.step_id}")
            for anc_id in step_ancestors:
                anc_step = step_map[anc_id]
                if (
                    anc_step.action == saga_coord.StepKind.COMMIT_STOCK
                    and anc_step.target_step == step.target_step
                ):
                    raise saga_coord.InvalidPlanError(
                        f"RENEW_LEASE {step.step_id} cannot follow COMMIT_STOCK on {step.target_step}"
                    )
        elif step.action == saga_coord.StepKind.COMMIT_STOCK:
            if (
                step.target_step is None
                or step.target_step not in step_ancestors
                or step_map[step.target_step].action != saga_coord.StepKind.RESERVE_STOCK
                or step.compensation != saga_coord.CompensationKind.NONE
            ):
                raise saga_coord.InvalidPlanError(f"Invalid COMMIT_STOCK step configuration: {step.step_id}")
        else:
            if step.target_step is not None or step.compensation != saga_coord.CompensationKind.NONE:
                raise saga_coord.InvalidPlanError(f"Invalid NOOP step configuration: {step.step_id}")

    def _validate_payload(self, payload: saga_coord.SagaPayload) -> None:
        if (
            payload.account_id == ""
            or payload.currency == ""
            or payload.sku == ""
            or payload.amount <= 0
            or payload.quantity <= 0
            or payload.ttl_ticks <= 0
        ):
            raise saga_coord.InvalidPayloadError("Saga payload fields must be non-empty and positive")

    def _require_active_saga(self, saga_id: saga_coord.SagaId) -> _SagaState:
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga_id: {saga_id}")
        saga = self._sagas[saga_id]
        if saga.status in _TERMINAL_STATUSES:
            raise saga_coord.SagaTerminalError(f"Saga {saga_id} is already in terminal status {saga.status.value}")
        return saga

    def _execute_forward_wave(
        self,
        saga: _SagaState,
        validated_plan: _ValidatedPlan,
        journal: audit_journal.AuditJournal,
    ) -> saga_coord.SagaStatus:
        saga.status = saga_coord.SagaStatus.RUNNING
        ready = sorted(
            (
                step
                for step in validated_plan.plan.steps
                if step.step_id not in saga.completed_set
                and all(dep in saga.completed_set for dep in step.depends_on)
            ),
            key=lambda step: step.step_id,
        )

        for step in ready:
            try:
                self._dispatch_forward_step(saga, step)
            except (
                ledger_vault.LedgerVaultError,
                ledger_vault.VaultUnavailableException,
                inventory_lock.InventoryLockError,
                inventory_lock.LockTimeoutException,
            ) as exc:
                self._append_journal_event(
                    journal,
                    saga.saga_id,
                    audit_journal.EventId(f"{saga.saga_id}:fail:{step.step_id}"),
                    audit_journal.JournalEventKind.STEP_FAILED,
                    step.step_id,
                    str(exc),
                )
                saga.status = saga_coord.SagaStatus.COMPENSATING
                return saga.status

            self._append_journal_event(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:complete:{step.step_id}"),
                audit_journal.JournalEventKind.STEP_COMPLETED,
                step.step_id,
                f"action={step.action.value}",
            )
            saga.completed_steps.append(step.step_id)
            saga.completed_set.add(step.step_id)

        if len(saga.completed_set) == len(validated_plan.plan.steps):
            self._mark_journal_terminal(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:terminal"),
                "completed",
            )
            saga.status = saga_coord.SagaStatus.COMPLETED

        return saga.status

    def _dispatch_forward_step(self, saga: _SagaState, step: saga_coord.SagaStepDef) -> None:
        if step.action == saga_coord.StepKind.HOLD_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.hold(
                ledger_vault.HoldId(f"{saga.saga_id}:{step.step_id}"),
                ledger_vault.AccountId(saga.payload.account_id),
                ledger_vault.CurrencyCode(saga.payload.currency),
                saga.payload.amount,
            )
        elif step.action == saga_coord.StepKind.CAPTURE_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.capture(ledger_vault.HoldId(f"{saga.saga_id}:{step.target_step}"))
        elif step.action == saga_coord.StepKind.RESERVE_STOCK:
            inv = get_singleton(inventory_lock.InventoryLock)
            inv.reserve(
                inventory_lock.LeaseId(f"{saga.saga_id}:{step.step_id}"),
                inventory_lock.SkuId(saga.payload.sku),
                saga.payload.quantity,
                saga.payload.ttl_ticks,
            )
        elif step.action == saga_coord.StepKind.RENEW_LEASE:
            inv = get_singleton(inventory_lock.InventoryLock)
            inv.extend_lease(
                inventory_lock.LeaseId(f"{saga.saga_id}:{step.target_step}"),
                saga.payload.ttl_ticks,
            )
        elif step.action == saga_coord.StepKind.COMMIT_STOCK:
            inv = get_singleton(inventory_lock.InventoryLock)
            inv.commit(inventory_lock.LeaseId(f"{saga.saga_id}:{step.target_step}"))

    def _pending_compensations(
        self,
        saga: _SagaState,
        validated_plan: _ValidatedPlan,
    ) -> List[saga_coord.SagaStepDef]:
        captured_holds: Set[saga_coord.StepId] = set()
        committed_leases: Set[saga_coord.StepId] = set()
        for sid in saga.completed_set:
            step = validated_plan.step_map[sid]
            if step.action == saga_coord.StepKind.CAPTURE_FUNDS and step.target_step is not None:
                captured_holds.add(step.target_step)
            elif step.action == saga_coord.StepKind.COMMIT_STOCK and step.target_step is not None:
                committed_leases.add(step.target_step)

        pending: List[saga_coord.SagaStepDef] = []
        for sid in reversed(validated_plan.topo_order):
            if sid not in saga.completed_set or sid in saga.compensated_set:
                continue
            step = validated_plan.step_map[sid]
            if step.compensation == saga_coord.CompensationKind.NONE:
                continue
            if (
                step.action == saga_coord.StepKind.HOLD_FUNDS
                and step.compensation == saga_coord.CompensationKind.RELEASE_HOLD
                and sid in captured_holds
            ):
                continue
            if (
                step.action == saga_coord.StepKind.RESERVE_STOCK
                and step.compensation == saga_coord.CompensationKind.RELEASE_STOCK
                and sid in committed_leases
            ):
                continue
            pending.append(step)
        return pending

    def _execute_next_compensation(
        self,
        saga: _SagaState,
        validated_plan: _ValidatedPlan,
        journal: audit_journal.AuditJournal,
    ) -> saga_coord.SagaStatus:
        pending = self._pending_compensations(saga, validated_plan)
        if not pending:
            self._mark_journal_terminal(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:terminal"),
                "compensated",
            )
            saga.status = saga_coord.SagaStatus.COMPENSATED
            return saga.status

        comp_step = pending[0]
        try:
            self._execute_compensation_with_retries(
                saga,
                comp_step,
                validated_plan.plan.max_compensation_retries,
            )
        except (
            ledger_vault.LedgerVaultError,
            ledger_vault.VaultUnavailableException,
            inventory_lock.InventoryLockError,
            inventory_lock.LockTimeoutException,
        ) as exc:
            self._append_journal_event(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:comp_fail:{comp_step.step_id}"),
                audit_journal.JournalEventKind.STEP_FAILED,
                comp_step.step_id,
                str(exc),
            )
            self._mark_journal_terminal(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:terminal"),
                "failed",
            )
            saga.status = saga_coord.SagaStatus.FAILED
            return saga.status

        self._append_journal_event(
            journal,
            saga.saga_id,
            audit_journal.EventId(f"{saga.saga_id}:compensate:{comp_step.step_id}"),
            audit_journal.JournalEventKind.STEP_COMPENSATED,
            comp_step.step_id,
            f"compensation={comp_step.compensation.value}",
        )
        saga.compensated_steps.append(comp_step.step_id)
        saga.compensated_set.add(comp_step.step_id)

        if len(pending) == 1:
            self._mark_journal_terminal(
                journal,
                saga.saga_id,
                audit_journal.EventId(f"{saga.saga_id}:terminal"),
                "compensated",
            )
            saga.status = saga_coord.SagaStatus.COMPENSATED

        return saga.status

    def _execute_compensation_with_retries(
        self,
        saga: _SagaState,
        step: saga_coord.SagaStepDef,
        max_retries: int,
    ) -> None:
        max_attempts = 1 + max_retries
        for attempt in range(max_attempts):
            try:
                self._dispatch_compensation_step(saga, step)
                return
            except (ledger_vault.VaultUnavailableException, inventory_lock.LockTimeoutException):
                if attempt == max_attempts - 1:
                    raise

    def _dispatch_compensation_step(self, saga: _SagaState, step: saga_coord.SagaStepDef) -> None:
        if step.compensation == saga_coord.CompensationKind.RELEASE_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.release(ledger_vault.HoldId(f"{saga.saga_id}:{step.step_id}"))
        elif step.compensation == saga_coord.CompensationKind.REFUND_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.refund(ledger_vault.HoldId(f"{saga.saga_id}:{step.target_step}"))
        else:
            inv = get_singleton(inventory_lock.InventoryLock)
            inv.release(inventory_lock.LeaseId(f"{saga.saga_id}:{step.step_id}"))

    def _extend_active_leases(
        self,
        saga: _SagaState,
        validated_plan: _ValidatedPlan,
    ) -> bool:
        committed_leases: Set[saga_coord.StepId] = set()
        for sid in saga.completed_set:
            step = validated_plan.step_map[sid]
            if step.action == saga_coord.StepKind.COMMIT_STOCK and step.target_step is not None:
                committed_leases.add(step.target_step)

        inv = get_singleton(inventory_lock.InventoryLock)
        for sid in validated_plan.topo_order:
            if sid not in saga.completed_set:
                continue
            step = validated_plan.step_map[sid]
            if step.action == saga_coord.StepKind.RESERVE_STOCK and sid not in committed_leases:
                try:
                    inv.extend_lease(
                        inventory_lock.LeaseId(f"{saga.saga_id}:{sid}"),
                        saga.payload.ttl_ticks,
                    )
                except (inventory_lock.InventoryLockError, inventory_lock.LockTimeoutException):
                    return False
        return True

    def _append_journal_event(
        self,
        journal: audit_journal.AuditJournal,
        saga_id: saga_coord.SagaId,
        event_id: audit_journal.EventId,
        kind: audit_journal.JournalEventKind,
        step_id: str,
        detail: str,
    ) -> audit_journal.JournalEvent:
        try:
            return journal.append_event(saga_id, event_id, kind, step_id, detail)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

    def _mark_journal_terminal(
        self,
        journal: audit_journal.AuditJournal,
        saga_id: saga_coord.SagaId,
        event_id: audit_journal.EventId,
        detail: str,
    ) -> audit_journal.JournalEvent:
        try:
            return journal.mark_terminal(saga_id, event_id, detail)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

    def _read_journal_events(
        self,
        journal: audit_journal.AuditJournal,
        saga_id: saga_coord.SagaId,
    ) -> Tuple[audit_journal.JournalEvent, ...]:
        try:
            return journal.read_saga_events(saga_id)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:31:20Z
# LAST_CHANGED: 2026-11-19T04:24:16Z
# CHANGES:
# - [2026-11-19T04:24:16Z] [kind:new] [Lines: 1-2, 5-753] Delta: Implement SagaCoordinatorImpl with DAG validation, wave execution, compensation retries, recovery, and atomic batching | Why: Initial implementation matching low/saga_coord_impl.pyi and low/saga_coord.pyi
# COVERAGE_AUDIT: 2026-11-19T04:31:20Z
# QA_AUDIT: 2026-11-19T04:31:01Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_045522_gemini-flash_saga_coord
# Timestamp: 2026-11-19T04:55:22.266980+00:00
# Benchmark Task: saga_coord
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 3
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,141,046
#   Cached Inbound Tokens:   19,667,497
#   Outbound Tokens:         227,847
#   Total Tokens:            21,036,390
#   Financial Cost ($USD):   $4.8955
#   Wall Clock Duration:     1243.92s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 3, lib: 4, qa: 6, test: 6, test_spec_qa: 6 (Total: 25)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       36
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: audit_journal.py ===
"""Audit journal interface definitions for saga event persistence."""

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
# LAST_CLEANED: 2026-11-19T04:56:01Z
# LAST_CHANGED: 2026-11-19T04:57:25Z
# CHANGES:
# - [2026-11-19T04:57:25Z] [kind:new] [Lines: 1-2, 5-7, 9-107] Delta: Implement audit_journal interface protocol, event types, and error classes | Why: Initial interface module alignment with low/audit_journal.pyi
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
"""Inventory lock interface definitions for SKU reservation leases."""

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
# LAST_CLEANED: 2026-11-19T04:56:01Z
# LAST_CHANGED: 2026-11-19T04:57:30Z
# CHANGES:
# - [2026-11-19T04:57:30Z] [kind:new] [Lines: 1-2, 5-7, 9-142] Delta: Implement inventory_lock interface protocol, lease types, and error classes | Why: Initial interface module alignment with low/inventory_lock.pyi
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
"""Ledger vault interface definitions for multi-currency escrow holds."""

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
# LAST_CLEANED: 2026-11-19T04:56:01Z
# LAST_CHANGED: 2026-11-19T04:57:34Z
# CHANGES:
# - [2026-11-19T04:57:34Z] [kind:new] [Lines: 1-2, 5-7, 9-144] Delta: Implement ledger_vault interface protocol, hold types, and error classes | Why: Initial interface module alignment with low/ledger_vault.pyi
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
"""Saga coordinator interface definitions and domain types."""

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
class SagaTerminalError(SagaCoordError):
    """Raised when stepping, running, or aborting a saga that is already in a terminal state."""


@data_type
class CoordinatorIOException(Exception):
    """Operational exception raised when an unrecoverable persistence or service I/O failure occurs."""


@poly_type
class SagaCoordinator(InTier[SystemTier], Protocol):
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
    ) -> SagaStatus:
        """Start a saga instance idempotently, admitting or queuing based on active capacity."""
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

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:56:01Z
# LAST_CHANGED: 2026-11-19T04:57:39Z
# CHANGES:
# - [2026-11-19T04:57:39Z] [kind:new] [Lines: 1-2, 5-289] Delta: Implement saga_coord interface protocol, domain types, and error classes | Why: Initial interface module alignment with low/saga_coord.pyi
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
"""Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import unreachable
from support.lib.lifecycle import InTier, SystemTier, get_singleton, singleton

from . import audit_journal, inventory_lock, ledger_vault, saga_coord

_ACTIVE_STATUSES: Tuple[saga_coord.SagaStatus, ...] = (
    saga_coord.SagaStatus.PENDING,
    saga_coord.SagaStatus.RUNNING,
    saga_coord.SagaStatus.COMPENSATING,
)

_TERMINAL_STATUSES: Tuple[saga_coord.SagaStatus, ...] = (
    saga_coord.SagaStatus.COMPLETED,
    saga_coord.SagaStatus.COMPENSATED,
    saga_coord.SagaStatus.FAILED,
)

_OPERATIONAL_EXCEPTIONS = (
    ledger_vault.VaultUnavailableException,
    inventory_lock.LockTimeoutException,
)

_CONTRACT_EXCEPTIONS = (
    ledger_vault.LedgerVaultError,
    inventory_lock.InventoryLockError,
)


@dataclass
class _SagaState:
    """Internal mutable execution state for a registered saga instance."""

    saga_id: saga_coord.SagaId
    plan: saga_coord.SagaPlan
    idempotency_key: saga_coord.IdempotencyKey
    payload: saga_coord.SagaPayload
    priority: int
    submission_seq: int
    status: saga_coord.SagaStatus
    epoch: int = 0
    completed_steps: List[saga_coord.StepId] = field(default_factory=list)
    compensated_steps: List[saga_coord.StepId] = field(default_factory=list)
    comp_retries_remaining: Dict[saga_coord.StepId, int] = field(default_factory=dict)


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator in the system tier."""

    tier = "system"

    def __init__(self) -> None:
        self._max_active_sagas: int = sys.maxsize
        self._max_per_account_sagas: int = sys.maxsize
        self._plans: Dict[saga_coord.PlanId, saga_coord.SagaPlan] = {}
        self._sagas: Dict[saga_coord.SagaId, _SagaState] = {}
        self._idempotency_index: Dict[
            saga_coord.IdempotencyKey,
            Tuple[saga_coord.SagaId, saga_coord.PlanId, saga_coord.SagaPayload],
        ] = {}
        self._submission_counter: int = 0

    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        if max_active_sagas <= 0 or max_per_account_sagas <= 0:
            raise saga_coord.InvalidSagaStateError(
                "Concurrency limits must be positive integers."
            )
        self._max_active_sagas = max_active_sagas
        self._max_per_account_sagas = max_per_account_sagas
        self._admit_queued_sagas()

    def register_saga_plan(self, plan: saga_coord.SagaPlan) -> None:
        """Validate and register a multi-step saga DAG plan."""
        if plan.plan_id in self._plans:
            raise saga_coord.DuplicatePlanError(
                f"Saga plan already registered: {plan.plan_id}"
            )
        if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
            raise saga_coord.InvalidPlanError(
                "Plan must contain at least one step and non-negative retry budget."
            )

        step_map: Dict[saga_coord.StepId, saga_coord.SagaStepDef] = {}
        for step in plan.steps:
            if step.step_id in step_map:
                raise saga_coord.InvalidPlanError(
                    f"Duplicate step_id in plan: {step.step_id}"
                )
            step_map[step.step_id] = step

        # Validate closed dependency references and build DAG adjacency.
        indegree: Dict[saga_coord.StepId, int] = {sid: 0 for sid in step_map}
        dependents: Dict[saga_coord.StepId, List[saga_coord.StepId]] = {
            sid: [] for sid in step_map
        }
        for step in plan.steps:
            seen_deps: Set[saga_coord.StepId] = set()
            for dep in step.depends_on:
                if dep not in step_map:
                    raise saga_coord.InvalidPlanError(
                        f"Unknown dependency {dep} in step {step.step_id}"
                    )
                if dep not in seen_deps:
                    seen_deps.add(dep)
                    indegree[step.step_id] += 1
                    dependents[dep].append(step.step_id)

        # Topological sort to detect cycles and compute per-step ancestors.
        queue: List[saga_coord.StepId] = [
            sid for sid, deg in indegree.items() if deg == 0
        ]
        topo_order: List[saga_coord.StepId] = []
        while queue:
            current = queue.pop(0)
            topo_order.append(current)
            for child in dependents[current]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)

        if len(topo_order) != len(plan.steps):
            raise saga_coord.InvalidPlanError(
                f"Cyclic dependency detected in plan {plan.plan_id}"
            )

        ancestors: Dict[saga_coord.StepId, Set[saga_coord.StepId]] = {}
        has_pivot_or_retriable_before: Dict[saga_coord.StepId, bool] = {}
        for sid in topo_order:
            step = step_map[sid]
            step_ancestors: Set[saga_coord.StepId] = set()
            prior_boundary = False
            for dep in step.depends_on:
                step_ancestors.add(dep)
                step_ancestors.update(ancestors[dep])
                dep_role = step_map[dep].role
                if (
                    dep_role in (saga_coord.StepRole.PIVOT, saga_coord.StepRole.RETRIABLE)
                    or has_pivot_or_retriable_before[dep]
                ):
                    prior_boundary = True
            ancestors[sid] = step_ancestors
            has_pivot_or_retriable_before[sid] = prior_boundary

            self._validate_step_role_and_pairing(
                step, step_map, step_ancestors, prior_boundary
            )

        self._plans[plan.plan_id] = plan

    def start_saga(
        self,
        saga_id: saga_coord.SagaId,
        plan_id: saga_coord.PlanId,
        idempotency_key: saga_coord.IdempotencyKey,
        payload: saga_coord.SagaPayload,
        priority: int = 0,
    ) -> saga_coord.SagaStatus:
        """Start a saga instance idempotently, admitting or queuing based on active capacity."""
        if plan_id not in self._plans:
            raise saga_coord.UnknownPlanError(f"Unknown saga plan: {plan_id}")
        self._validate_payload(payload)

        if idempotency_key in self._idempotency_index:
            bound_saga_id, bound_plan_id, bound_payload = self._idempotency_index[
                idempotency_key
            ]
            if (
                bound_saga_id != saga_id
                or bound_plan_id != plan_id
                or bound_payload != payload
            ):
                raise saga_coord.IdempotencyConflictError(
                    f"Idempotency key conflict for {idempotency_key}"
                )
            return self._sagas[bound_saga_id].status

        if saga_id in self._sagas:
            raise saga_coord.DuplicateSagaError(
                f"Saga already registered with different idempotency key: {saga_id}"
            )

        account_non_terminal = self._account_non_terminal_count(payload.account_id)
        if account_non_terminal + 1 > self._max_per_account_sagas:
            raise saga_coord.QuotaExceededError(
                f"Per-account saga quota exceeded for {payload.account_id}"
            )

        initial_status = (
            saga_coord.SagaStatus.PENDING
            if self._active_count() < self._max_active_sagas
            else saga_coord.SagaStatus.QUEUED
        )

        journal = get_singleton(audit_journal.AuditJournal)
        self._append_journal_event(
            journal,
            saga_id,
            0,
            self._event_id(saga_id, 0, "start"),
            audit_journal.JournalEventKind.SAGA_STARTED,
            "",
            f"plan={plan_id}",
        )

        self._submission_counter += 1
        plan = self._plans[plan_id]
        state = _SagaState(
            saga_id=saga_id,
            plan=plan,
            idempotency_key=idempotency_key,
            payload=payload,
            priority=priority,
            submission_seq=self._submission_counter,
            status=initial_status,
            epoch=0,
            comp_retries_remaining={
                s.step_id: plan.max_compensation_retries for s in plan.steps
            },
        )
        self._sagas[saga_id] = state
        self._idempotency_index[idempotency_key] = (saga_id, plan_id, payload)
        return initial_status

    def step_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        state = self._require_steppable_saga(saga_id)

        if state.status == saga_coord.SagaStatus.COMPENSATING:
            return self._execute_next_compensation_step(state)

        return self._execute_forward_wave(state)

    def run_to_completion(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Execute forward waves and any required compensations or post-pivot retries until terminal."""
        state = self._require_steppable_saga(saga_id)
        return self._drive_to_completion(state)

    def abort_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        state = self._sagas[saga_id]
        if state.status in _TERMINAL_STATUSES:
            raise saga_coord.SagaTerminalError(
                f"Cannot abort terminal saga: {saga_id}"
            )
        if self._is_pivot_completed(state):
            raise saga_coord.PivotReachedError(
                f"Cannot abort post-pivot saga: {saga_id}"
            )

        journal = get_singleton(audit_journal.AuditJournal)
        if state.status == saga_coord.SagaStatus.QUEUED:
            self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPENSATED)
            return state.status

        self._append_journal_event(
            journal,
            state.saga_id,
            state.epoch,
            self._event_id(state.saga_id, state.epoch, "abort"),
            audit_journal.JournalEventKind.STEP_FAILED,
            "",
            "aborted",
        )

        if self._remaining_compensable_steps(state):
            state.status = saga_coord.SagaStatus.COMPENSATING
            return state.status

        self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPENSATED)
        self._admit_queued_sagas()
        return state.status

    def requeue_failed_saga(
        self, saga_id: saga_coord.SagaId, extra_retries: int
    ) -> saga_coord.SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        if extra_retries <= 0:
            raise saga_coord.InvalidPayloadError(
                "extra_retries must be a positive integer."
            )
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        state = self._sagas[saga_id]
        if state.status != saga_coord.SagaStatus.FAILED:
            raise saga_coord.InvalidSagaStateError(
                f"Saga must be FAILED to requeue: {saga_id}"
            )
        if self._is_pivot_completed(state):
            raise saga_coord.PivotReachedError(
                f"Cannot requeue post-pivot saga: {saga_id}"
            )

        compensated_set = set(state.compensated_steps)
        for sid in state.completed_steps:
            if sid not in compensated_set:
                state.comp_retries_remaining[sid] = (
                    state.comp_retries_remaining.get(sid, 0) + extra_retries
                )

        # Advance to a fresh journal epoch so prior terminal seals remain immutable.
        state.epoch += 1
        if self._remaining_compensable_steps(state):
            state.status = saga_coord.SagaStatus.COMPENSATING
        else:
            with unreachable:
                state.status = saga_coord.SagaStatus.COMPENSATED
        return state.status

    def recover_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status."""
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        state = self._sagas[saga_id]

        journal = get_singleton(audit_journal.AuditJournal)
        all_events: List[audit_journal.JournalEvent] = []
        current_epoch_events: Tuple[audit_journal.JournalEvent, ...] = ()
        for ep in range(state.epoch + 1):
            try:
                ep_events = journal.read_saga_events(
                    self._journal_key(saga_id, ep)
                )
            except audit_journal.JournalIOException as exc:
                raise saga_coord.CoordinatorIOException(str(exc)) from exc
            all_events.extend(ep_events)
            if ep == state.epoch:
                current_epoch_events = ep_events

        completed_seen: Set[saga_coord.StepId] = set()
        reconciled_completed: List[saga_coord.StepId] = []
        compensated_seen: Set[saga_coord.StepId] = set()
        reconciled_compensated: List[saga_coord.StepId] = []
        for ev in all_events:
            if ev.kind == audit_journal.JournalEventKind.STEP_COMPLETED and ev.step_id:
                sid = saga_coord.StepId(ev.step_id)
                if sid not in completed_seen:
                    completed_seen.add(sid)
                    reconciled_completed.append(sid)
            elif ev.kind == audit_journal.JournalEventKind.STEP_COMPENSATED and ev.step_id:
                sid = saga_coord.StepId(ev.step_id)
                if sid not in compensated_seen:
                    compensated_seen.add(sid)
                    reconciled_compensated.append(sid)

        state.completed_steps = reconciled_completed
        state.compensated_steps = reconciled_compensated

        terminal_event: Optional[audit_journal.JournalEvent] = None
        current_failed_events: List[audit_journal.JournalEvent] = []
        for ev in current_epoch_events:
            if ev.kind == audit_journal.JournalEventKind.SAGA_TERMINATED:
                terminal_event = ev
            elif ev.kind == audit_journal.JournalEventKind.STEP_FAILED:
                current_failed_events.append(ev)

        if terminal_event is not None:
            state.status = self._status_from_terminal_detail(terminal_event.detail)
            self._admit_queued_sagas()
            return state.status

        # Seal FAILED when an unsealed STEP_FAILED exists for an already-completed uncompensated step.
        for ev in current_failed_events:
            if ev.step_id:
                failed_sid = saga_coord.StepId(ev.step_id)
                if failed_sid in completed_seen and failed_sid not in compensated_seen:
                    self._seal_terminal(journal, state, saga_coord.SagaStatus.FAILED)
                    self._admit_queued_sagas()
                    return state.status

        if state.status == saga_coord.SagaStatus.QUEUED:
            return state.status

        pivot_done = self._is_pivot_completed(state)
        if state.status == saga_coord.SagaStatus.COMPENSATING or (
            current_failed_events and not pivot_done
        ):
            state.status = saga_coord.SagaStatus.COMPENSATING
            return self._drive_to_completion(state)

        # Extend active uncommitted RESERVE_STOCK leases before resuming forward execution.
        if len(state.completed_steps) < len(state.plan.steps):
            if not self._extend_active_leases(state, journal):
                if pivot_done:
                    self._seal_terminal(journal, state, saga_coord.SagaStatus.FAILED)
                    self._admit_queued_sagas()
                    return state.status
                state.status = saga_coord.SagaStatus.COMPENSATING
                return self._drive_to_completion(state)

        if state.status == saga_coord.SagaStatus.PENDING:
            state.status = saga_coord.SagaStatus.RUNNING

        return self._drive_to_completion(state)

    def submit_saga_batch(
        self,
        requests: Sequence[saga_coord.SagaBatchItem],
    ) -> Tuple[saga_coord.SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure."""
        if len(requests) == 0:
            raise saga_coord.InvalidBatchError("Batch requests must not be empty.")

        seen_sagas: Set[saga_coord.SagaId] = set()
        seen_keys: Set[saga_coord.IdempotencyKey] = set()
        for item in requests:
            if item.saga_id in seen_sagas or item.idempotency_key in seen_keys:
                raise saga_coord.InvalidBatchError(
                    "Batch contains duplicate saga_id or idempotency_key."
                )
            seen_sagas.add(item.saga_id)
            seen_keys.add(item.idempotency_key)

        new_items: List[saga_coord.SagaBatchItem] = []
        account_new_counts: Dict[str, int] = {}

        for item in requests:
            if item.plan_id not in self._plans:
                raise saga_coord.UnknownPlanError(f"Unknown saga plan: {item.plan_id}")
            self._validate_payload(item.payload)

            if item.idempotency_key in self._idempotency_index:
                bound_saga_id, bound_plan_id, bound_payload = self._idempotency_index[
                    item.idempotency_key
                ]
                if (
                    bound_saga_id != item.saga_id
                    or bound_plan_id != item.plan_id
                    or bound_payload != item.payload
                ):
                    raise saga_coord.IdempotencyConflictError(
                        f"Idempotency key conflict for {item.idempotency_key}"
                    )
            elif item.saga_id in self._sagas:
                raise saga_coord.DuplicateSagaError(
                    f"Saga already registered with different idempotency key: {item.saga_id}"
                )
            else:
                new_items.append(item)
                account_new_counts[item.payload.account_id] = (
                    account_new_counts.get(item.payload.account_id, 0) + 1
                )

        for account_id, delta in account_new_counts.items():
            if self._account_non_terminal_count(account_id) + delta > self._max_per_account_sagas:
                raise saga_coord.QuotaExceededError(
                    f"Per-account saga quota exceeded for {account_id}"
                )

        journal = get_singleton(audit_journal.AuditJournal)
        staged_states: Dict[saga_coord.SagaId, _SagaState] = {}
        staged_seq = self._submission_counter

        for item in new_items:
            self._append_journal_event(
                journal,
                item.saga_id,
                0,
                self._event_id(item.saga_id, 0, "start"),
                audit_journal.JournalEventKind.SAGA_STARTED,
                "",
                f"plan={item.plan_id}",
            )
            staged_seq += 1
            plan = self._plans[item.plan_id]
            staged_states[item.saga_id] = _SagaState(
                saga_id=item.saga_id,
                plan=plan,
                idempotency_key=item.idempotency_key,
                payload=item.payload,
                priority=item.priority,
                submission_seq=staged_seq,
                status=saga_coord.SagaStatus.QUEUED,
                epoch=0,
                comp_retries_remaining={
                    s.step_id: plan.max_compensation_retries for s in plan.steps
                },
            )

        # Commit staged records and admit queued sagas in priority order.
        self._submission_counter = staged_seq
        for item in new_items:
            self._sagas[item.saga_id] = staged_states[item.saga_id]
            self._idempotency_index[item.idempotency_key] = (
                item.saga_id,
                item.plan_id,
                item.payload,
            )

        self._admit_queued_sagas()

        return tuple(self._sagas[item.saga_id].status for item in requests)

    def saga_status(self, saga_id: saga_coord.SagaId) -> Optional[saga_coord.SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        state = self._sagas.get(saga_id)
        return state.status if state is not None else None

    def completed_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        state = self._sagas.get(saga_id)
        return tuple(state.completed_steps) if state is not None else ()

    def compensated_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        state = self._sagas.get(saga_id)
        return tuple(state.compensated_steps) if state is not None else ()

    def active_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        return tuple(
            sorted(
                sid
                for sid, rec in self._sagas.items()
                if rec.status in _ACTIVE_STATUSES
            )
        )

    def queued_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        queued = [
            rec
            for rec in self._sagas.values()
            if rec.status == saga_coord.SagaStatus.QUEUED
        ]
        queued.sort(key=lambda rec: (-rec.priority, rec.submission_seq))
        return tuple(rec.saga_id for rec in queued)

    def plan_exists(self, plan_id: saga_coord.PlanId) -> bool:
        """Return True when plan_id is registered."""
        return plan_id in self._plans

    def _validate_step_role_and_pairing(
        self,
        step: saga_coord.SagaStepDef,
        step_map: Dict[saga_coord.StepId, saga_coord.SagaStepDef],
        ancestors: Set[saga_coord.StepId],
        prior_boundary: bool,
    ) -> None:
        """Validate step role ordering and action/compensation/target_step pairing."""
        if step.role == saga_coord.StepRole.COMPENSATABLE:
            if prior_boundary:
                raise saga_coord.InvalidPlanError(
                    f"Compensatable step {step.step_id} cannot follow pivot or retriable step."
                )
        else:
            if step.compensation != saga_coord.CompensationKind.NONE:
                raise saga_coord.InvalidPlanError(
                    f"Pivot or retriable step {step.step_id} must have NONE compensation."
                )
            if step.role == saga_coord.StepRole.PIVOT and prior_boundary:
                raise saga_coord.InvalidPlanError(
                    f"Multiple pivots or pivot after retriable on path to {step.step_id}."
                )

        action = step.action
        comp = step.compensation
        target = step.target_step

        if action == saga_coord.StepKind.HOLD_FUNDS:
            if target is not None or comp not in (
                saga_coord.CompensationKind.RELEASE_HOLD,
                saga_coord.CompensationKind.NONE,
            ):
                raise saga_coord.InvalidPlanError(
                    f"Invalid HOLD_FUNDS configuration in step {step.step_id}."
                )
        elif action == saga_coord.StepKind.CAPTURE_FUNDS:
            if (
                target is None
                or target not in ancestors
                or step_map[target].action != saga_coord.StepKind.HOLD_FUNDS
                or comp
                not in (
                    saga_coord.CompensationKind.REFUND_HOLD,
                    saga_coord.CompensationKind.NONE,
                )
            ):
                raise saga_coord.InvalidPlanError(
                    f"Invalid CAPTURE_FUNDS configuration in step {step.step_id}."
                )
        elif action == saga_coord.StepKind.RESERVE_STOCK:
            if target is not None or comp not in (
                saga_coord.CompensationKind.RELEASE_STOCK,
                saga_coord.CompensationKind.NONE,
            ):
                raise saga_coord.InvalidPlanError(
                    f"Invalid RESERVE_STOCK configuration in step {step.step_id}."
                )
        elif action in (
            saga_coord.StepKind.RENEW_LEASE,
            saga_coord.StepKind.COMMIT_STOCK,
        ):
            if (
                target is None
                or target not in ancestors
                or step_map[target].action != saga_coord.StepKind.RESERVE_STOCK
                or comp != saga_coord.CompensationKind.NONE
            ):
                raise saga_coord.InvalidPlanError(
                    f"Invalid {action.value} configuration in step {step.step_id}."
                )
        else:
            # NOOP step must not target another step and must use NONE compensation.
            if target is not None or comp != saga_coord.CompensationKind.NONE:
                raise saga_coord.InvalidPlanError(
                    f"Invalid NOOP configuration in step {step.step_id}."
                )

    def _validate_payload(self, payload: saga_coord.SagaPayload) -> None:
        """Validate saga payload identifiers, numeric fields, and step overrides."""
        if (
            not payload.account_id.strip()
            or not payload.currency.strip()
            or not payload.sku.strip()
            or payload.amount <= 0
            or payload.quantity <= 0
            or payload.ttl_ticks <= 0
        ):
            raise saga_coord.InvalidPayloadError("Invalid saga payload fields.")

        seen_overrides: Set[saga_coord.StepId] = set()
        for ov in payload.step_overrides:
            if (
                not ov.step_id.strip()
                or ov.step_id in seen_overrides
                or not ov.account_id.strip()
                or not ov.currency.strip()
                or not ov.sku.strip()
                or ov.amount <= 0
                or ov.quantity <= 0
            ):
                raise saga_coord.InvalidPayloadError(
                    f"Invalid step_override in payload: {ov.step_id}"
                )
            seen_overrides.add(ov.step_id)

    def _require_steppable_saga(self, saga_id: saga_coord.SagaId) -> _SagaState:
        """Ensure saga exists, is admitted, and is non-terminal."""
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        state = self._sagas[saga_id]
        if state.status == saga_coord.SagaStatus.QUEUED:
            raise saga_coord.SagaQueuedError(f"Saga is queued awaiting admission: {saga_id}")
        if state.status in _TERMINAL_STATUSES:
            raise saga_coord.SagaTerminalError(f"Saga is already terminal: {saga_id}")
        return state

    def _active_count(self) -> int:
        """Count currently admitted non-terminal sagas."""
        return sum(1 for rec in self._sagas.values() if rec.status in _ACTIVE_STATUSES)

    def _account_non_terminal_count(self, account_id: str) -> int:
        """Count non-terminal sagas (including queued) owned by account_id."""
        return sum(
            1
            for rec in self._sagas.values()
            if rec.payload.account_id == account_id
            and rec.status not in _TERMINAL_STATUSES
        )

    def _admit_queued_sagas(self) -> None:
        """Admit queued sagas in descending priority and ascending submission order up to capacity."""
        active = self._active_count()
        if active >= self._max_active_sagas:
            return
        queued = [
            rec
            for rec in self._sagas.values()
            if rec.status == saga_coord.SagaStatus.QUEUED
        ]
        queued.sort(key=lambda rec: (-rec.priority, rec.submission_seq))
        for rec in queued:
            if active >= self._max_active_sagas:
                break
            rec.status = saga_coord.SagaStatus.PENDING
            active += 1

    def _drive_to_completion(self, state: _SagaState) -> saga_coord.SagaStatus:
        """Advance a saga through waves and compensations until a terminal state is reached."""
        while state.status not in _TERMINAL_STATUSES:
            self.step_saga(state.saga_id)
        return state.status

    def _execute_forward_wave(self, state: _SagaState) -> saga_coord.SagaStatus:
        """Execute all currently ready forward steps in lexicographical order."""
        if state.status == saga_coord.SagaStatus.PENDING:
            state.status = saga_coord.SagaStatus.RUNNING

        completed_set = set(state.completed_steps)
        ready_steps = sorted(
            (
                step
                for step in state.plan.steps
                if step.step_id not in completed_set
                and all(dep in completed_set for dep in step.depends_on)
            ),
            key=lambda s: s.step_id,
        )

        journal = get_singleton(audit_journal.AuditJournal)
        vault = get_singleton(ledger_vault.LedgerVault)
        inv = get_singleton(inventory_lock.InventoryLock)

        for step in ready_steps:
            pivot_done = self._is_pivot_completed(state)
            try:
                self._dispatch_forward_step_with_retries(
                    state, step, pivot_done, vault, inv
                )
            except (*_OPERATIONAL_EXCEPTIONS, *_CONTRACT_EXCEPTIONS) as exc:
                self._append_journal_event(
                    journal,
                    state.saga_id,
                    state.epoch,
                    self._event_id(
                        state.saga_id, state.epoch, f"step_failed:{step.step_id}"
                    ),
                    audit_journal.JournalEventKind.STEP_FAILED,
                    step.step_id,
                    str(exc),
                )
                if pivot_done:
                    self._seal_terminal(journal, state, saga_coord.SagaStatus.FAILED)
                    self._admit_queued_sagas()
                    return state.status

                if self._remaining_compensable_steps(state):
                    state.status = saga_coord.SagaStatus.COMPENSATING
                    return state.status

                self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPENSATED)
                self._admit_queued_sagas()
                return state.status

            self._append_journal_event(
                journal,
                state.saga_id,
                state.epoch,
                self._event_id(
                    state.saga_id, state.epoch, f"step_completed:{step.step_id}"
                ),
                audit_journal.JournalEventKind.STEP_COMPLETED,
                step.step_id,
                step.action.value,
            )
            state.completed_steps.append(step.step_id)

        if len(state.completed_steps) == len(state.plan.steps):
            self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPLETED)
            self._admit_queued_sagas()

        return state.status

    def _dispatch_forward_step_with_retries(
        self,
        state: _SagaState,
        step: saga_coord.SagaStepDef,
        pivot_done: bool,
        vault: ledger_vault.LedgerVault,
        inv: inventory_lock.InventoryLock,
    ) -> None:
        """Dispatch a forward step, retrying post-pivot retriable steps on operational faults."""
        retries_left = (
            state.plan.max_compensation_retries
            if (pivot_done and step.role == saga_coord.StepRole.RETRIABLE)
            else 0
        )
        while True:
            try:
                self._dispatch_forward_step_once(state, step, vault, inv)
                return
            except _OPERATIONAL_EXCEPTIONS:
                if retries_left <= 0:
                    raise
                retries_left -= 1

    def _dispatch_forward_step_once(
        self,
        state: _SagaState,
        step: saga_coord.SagaStepDef,
        vault: ledger_vault.LedgerVault,
        inv: inventory_lock.InventoryLock,
    ) -> None:
        """Execute one forward step against LedgerVault or InventoryLock."""
        account_id, currency, amount, sku, quantity = self._resolve_step_resources(
            state.payload, step.step_id
        )
        action = step.action

        if action == saga_coord.StepKind.HOLD_FUNDS:
            vault.hold(
                self._hold_id(state.saga_id, step.step_id),
                ledger_vault.AccountId(account_id),
                ledger_vault.CurrencyCode(currency),
                amount,
            )
        elif action == saga_coord.StepKind.CAPTURE_FUNDS:
            assert step.target_step is not None
            vault.capture(self._hold_id(state.saga_id, step.target_step))
        elif action == saga_coord.StepKind.RESERVE_STOCK:
            inv.reserve(
                self._lease_id(state.saga_id, step.step_id),
                inventory_lock.SkuId(sku),
                quantity,
                state.payload.ttl_ticks,
            )
        elif action == saga_coord.StepKind.RENEW_LEASE:
            assert step.target_step is not None
            inv.extend_lease(
                self._lease_id(state.saga_id, step.target_step),
                state.payload.ttl_ticks,
            )
        elif action == saga_coord.StepKind.COMMIT_STOCK:
            assert step.target_step is not None
            inv.commit(self._lease_id(state.saga_id, step.target_step))

    def _execute_next_compensation_step(
        self, state: _SagaState
    ) -> saga_coord.SagaStatus:
        """Execute the next reverse-topological compensation step."""
        journal = get_singleton(audit_journal.AuditJournal)
        remaining = self._remaining_compensable_steps(state)
        if not remaining:
            self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPENSATED)
            self._admit_queued_sagas()
            return state.status

        step = remaining[0]
        vault = get_singleton(ledger_vault.LedgerVault)
        inv = get_singleton(inventory_lock.InventoryLock)

        try:
            self._dispatch_compensation_with_retries(state, step, vault, inv)
        except (*_OPERATIONAL_EXCEPTIONS, *_CONTRACT_EXCEPTIONS) as exc:
            self._append_journal_event(
                journal,
                state.saga_id,
                state.epoch,
                self._event_id(
                    state.saga_id, state.epoch, f"step_failed:{step.step_id}"
                ),
                audit_journal.JournalEventKind.STEP_FAILED,
                step.step_id,
                str(exc),
            )
            self._seal_terminal(journal, state, saga_coord.SagaStatus.FAILED)
            self._admit_queued_sagas()
            return state.status

        self._append_journal_event(
            journal,
            state.saga_id,
            state.epoch,
            self._event_id(
                state.saga_id, state.epoch, f"step_compensated:{step.step_id}"
            ),
            audit_journal.JournalEventKind.STEP_COMPENSATED,
            step.step_id,
            step.compensation.value,
        )
        state.compensated_steps.append(step.step_id)

        if not self._remaining_compensable_steps(state):
            self._seal_terminal(journal, state, saga_coord.SagaStatus.COMPENSATED)
            self._admit_queued_sagas()

        return state.status

    def _dispatch_compensation_with_retries(
        self,
        state: _SagaState,
        step: saga_coord.SagaStepDef,
        vault: ledger_vault.LedgerVault,
        inv: inventory_lock.InventoryLock,
    ) -> None:
        """Dispatch a compensating action with bounded retries on operational exceptions."""
        while True:
            try:
                self._dispatch_compensation_once(state, step, vault, inv)
                return
            except _OPERATIONAL_EXCEPTIONS:
                retries_left = state.comp_retries_remaining.get(step.step_id, 0)
                if retries_left <= 0:
                    raise
                state.comp_retries_remaining[step.step_id] = retries_left - 1

    def _dispatch_compensation_once(
        self,
        state: _SagaState,
        step: saga_coord.SagaStepDef,
        vault: ledger_vault.LedgerVault,
        inv: inventory_lock.InventoryLock,
    ) -> None:
        """Execute one compensation action against LedgerVault or InventoryLock."""
        comp = step.compensation
        if comp == saga_coord.CompensationKind.RELEASE_HOLD:
            vault.release(self._hold_id(state.saga_id, step.step_id))
        elif comp == saga_coord.CompensationKind.REFUND_HOLD:
            assert step.target_step is not None
            vault.refund(self._hold_id(state.saga_id, step.target_step))
        elif comp == saga_coord.CompensationKind.RELEASE_STOCK:
            inv.release(self._lease_id(state.saga_id, step.step_id))

    def _remaining_compensable_steps(
        self, state: _SagaState
    ) -> List[saga_coord.SagaStepDef]:
        """Return uncompensated completed steps in reverse-topological order, skipping superseded releases."""
        step_map = {s.step_id: s for s in state.plan.steps}
        compensated_set = set(state.compensated_steps)

        # Releases of holds or leases are superseded once captured or committed.
        superseded_steps: Set[saga_coord.StepId] = set()
        for sid in state.completed_steps:
            sdef = step_map[sid]
            if (
                sdef.action
                in (saga_coord.StepKind.CAPTURE_FUNDS, saga_coord.StepKind.COMMIT_STOCK)
                and sdef.target_step is not None
            ):
                superseded_steps.add(sdef.target_step)

        result: List[saga_coord.SagaStepDef] = []
        for sid in reversed(state.completed_steps):
            sdef = step_map[sid]
            if (
                sid not in compensated_set
                and sid not in superseded_steps
                and sdef.compensation != saga_coord.CompensationKind.NONE
            ):
                result.append(sdef)
        return result

    def _extend_active_leases(
        self, state: _SagaState, journal: audit_journal.AuditJournal
    ) -> bool:
        """Extend all active uncommitted RESERVE_STOCK leases prior to resuming forward execution."""
        step_map = {s.step_id: s for s in state.plan.steps}
        compensated_set = set(state.compensated_steps)
        committed_targets: Set[saga_coord.StepId] = set()
        for sid in state.completed_steps:
            target = step_map[sid].target_step
            if (
                step_map[sid].action == saga_coord.StepKind.COMMIT_STOCK
                and target is not None
            ):
                committed_targets.add(target)

        inv = get_singleton(inventory_lock.InventoryLock)
        for sid in state.completed_steps:
            sdef = step_map[sid]
            if (
                sdef.action == saga_coord.StepKind.RESERVE_STOCK
                and sid not in compensated_set
                and sid not in committed_targets
            ):
                lease_id = self._lease_id(state.saga_id, sid)
                retries_left = state.plan.max_compensation_retries
                while True:
                    try:
                        inv.extend_lease(lease_id, state.payload.ttl_ticks)
                        break
                    except _OPERATIONAL_EXCEPTIONS as exc:
                        if retries_left <= 0:
                            self._append_journal_event(
                                journal,
                                state.saga_id,
                                state.epoch,
                                self._event_id(
                                    state.saga_id,
                                    state.epoch,
                                    f"step_failed:extend:{sid}",
                                ),
                                audit_journal.JournalEventKind.STEP_FAILED,
                                "",
                                str(exc),
                            )
                            return False
                        retries_left -= 1
                    except inventory_lock.InventoryLockError as exc:
                        self._append_journal_event(
                            journal,
                            state.saga_id,
                            state.epoch,
                            self._event_id(
                                state.saga_id,
                                state.epoch,
                                f"step_failed:extend:{sid}",
                            ),
                            audit_journal.JournalEventKind.STEP_FAILED,
                            "",
                            str(exc),
                        )
                        return False
        return True

    def _is_pivot_completed(self, state: _SagaState) -> bool:
        """Return True when any completed step has role PIVOT."""
        step_map = {s.step_id: s for s in state.plan.steps}
        return any(
            step_map[sid].role == saga_coord.StepRole.PIVOT
            for sid in state.completed_steps
        )

    def _resolve_step_resources(
        self, payload: saga_coord.SagaPayload, step_id: saga_coord.StepId
    ) -> Tuple[str, str, int, str, int]:
        """Resolve resource bindings for step_id using step_overrides when present."""
        for ov in payload.step_overrides:
            if ov.step_id == step_id:
                return ov.account_id, ov.currency, ov.amount, ov.sku, ov.quantity
        return (
            payload.account_id,
            payload.currency,
            payload.amount,
            payload.sku,
            payload.quantity,
        )

    def _append_journal_event(
        self,
        journal: audit_journal.AuditJournal,
        saga_id: saga_coord.SagaId,
        epoch: int,
        event_id: audit_journal.EventId,
        kind: audit_journal.JournalEventKind,
        step_id: str,
        detail: str,
    ) -> None:
        """Append an event to AuditJournal translating JournalIOException to CoordinatorIOException."""
        try:
            journal.append_event(
                self._journal_key(saga_id, epoch),
                event_id,
                kind,
                step_id,
                detail,
            )
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

    def _seal_terminal(
        self,
        journal: audit_journal.AuditJournal,
        state: _SagaState,
        terminal_status: saga_coord.SagaStatus,
    ) -> None:
        """Seal the current epoch stream via AuditJournal.mark_terminal and update state."""
        try:
            journal.mark_terminal(
                self._journal_key(state.saga_id, state.epoch),
                self._event_id(
                    state.saga_id, state.epoch, f"terminal:{terminal_status.value}"
                ),
                terminal_status.value,
            )
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc
        state.status = terminal_status

    def _status_from_terminal_detail(self, detail: str) -> saga_coord.SagaStatus:
        """Map terminal seal detail back to a terminal SagaStatus."""
        lowered = detail.lower()
        if saga_coord.SagaStatus.COMPLETED.value in lowered:
            return saga_coord.SagaStatus.COMPLETED
        if saga_coord.SagaStatus.COMPENSATED.value in lowered:
            return saga_coord.SagaStatus.COMPENSATED
        return saga_coord.SagaStatus.FAILED

    def _journal_key(self, saga_id: saga_coord.SagaId, epoch: int) -> str:
        """Return durable AuditJournal stream key for saga_id and epoch."""
        if epoch == 0:
            return str(saga_id)
        return f"{saga_id}#epoch:{epoch}"

    def _event_id(
        self, saga_id: saga_coord.SagaId, epoch: int, suffix: str
    ) -> audit_journal.EventId:
        """Construct a deterministic idempotent EventId."""
        return audit_journal.EventId(f"{saga_id}:e{epoch}:{suffix}")

    def _hold_id(
        self, saga_id: saga_coord.SagaId, step_id: saga_coord.StepId
    ) -> ledger_vault.HoldId:
        """Construct a deterministic HoldId for a saga step."""
        return ledger_vault.HoldId(f"{saga_id}:{step_id}:hold")

    def _lease_id(
        self, saga_id: saga_coord.SagaId, step_id: saga_coord.StepId
    ) -> inventory_lock.LeaseId:
        """Construct a deterministic LeaseId for a saga step."""
        return inventory_lock.LeaseId(f"{saga_id}:{step_id}:lease")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T05:15:58Z
# LAST_CHANGED: 2026-11-19T05:12:08Z
# CHANGES:
# - [2026-11-19T05:00:34Z] [kind:new] [Lines: 1-2, 5-8, 10-315, 318-1102] Delta: Implement SagaCoordinatorImpl with DAG validation, forward/compensation dispatch, recovery, and batching | Why: Full implementation of SagaCoordinator matching low/saga_coord.pyi and low/saga_coord_impl.pyi
# - [2026-11-19T05:12:08Z] [kind:fix] [Lines: 9, 316-317] Delta: Quarantine unreachable else branch in requeue_failed_saga with with unreachable: | Why: Resolve coverage feedback on unreachable empty-compensation branch for pre-pivot FAILED sagas
# COVERAGE_AUDIT: 2026-11-19T05:15:58Z
# QA_AUDIT: 2026-11-19T05:15:34Z
# --- END AUTOFAB METADATA ---

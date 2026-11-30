# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_033231_gemini-flash_saga_coord
# Timestamp: 2026-11-19T03:32:31.564503+00:00
# Benchmark Task: saga_coord
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 752,546
#   Cached Inbound Tokens:   9,766,839
#   Outbound Tokens:         175,452
#   Total Tokens:            10,694,837
#   Financial Cost ($USD):   $3.1772
#   Wall Clock Duration:     1100.20s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 4, lib: 3, qa: 4, test: 4, test_spec_qa: 4 (Total: 19)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       25
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: audit_journal.py ===
"""Audit journal interface definitions and data types."""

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
# LAST_CLEANED: 2026-11-19T03:33:08Z
# LAST_CHANGED: 2026-11-19T03:38:00Z
# CHANGES:
# - [2026-11-19T03:38:00Z] [kind:new] [Lines: 1-2, 5-7, 9-107] Delta: Implement audit_journal interface protocol, data types, and exceptions | Why: Realize low/audit_journal.pyi specification in lib/audit_journal.py
# --- END AUTOFAB METADATA ---


# === File: inventory_lock.py ===
"""Inventory lock interface definitions and data types."""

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
# LAST_CLEANED: 2026-11-19T03:33:08Z
# LAST_CHANGED: 2026-11-19T03:38:04Z
# CHANGES:
# - [2026-11-19T03:38:04Z] [kind:new] [Lines: 1-2, 5-7, 9-142] Delta: Implement inventory_lock interface protocol, data types, and exceptions | Why: Realize low/inventory_lock.pyi specification in lib/inventory_lock.py
# --- END AUTOFAB METADATA ---


# === File: ledger_vault.py ===
"""Ledger vault interface definitions and data types."""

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
# LAST_CLEANED: 2026-11-19T03:33:08Z
# LAST_CHANGED: 2026-11-19T03:38:09Z
# CHANGES:
# - [2026-11-19T03:38:09Z] [kind:new] [Lines: 1-2, 5-7, 9-144] Delta: Implement ledger_vault interface protocol, data types, and exceptions | Why: Realize low/ledger_vault.pyi specification in lib/ledger_vault.py
# --- END AUTOFAB METADATA ---


# === File: saga_coord.py ===
"""Saga coordinator interface definitions and data types."""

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
    """Definition of a single step node in a saga DAG plan."""

    step_id: StepId
    depends_on: Tuple[StepId, ...]
    action: StepKind
    compensation: CompensationKind
    target_step: Optional[StepId] = None


@data_type
@dataclass(frozen=True)
class SagaPlan:
    """Validated DAG template for saga execution."""

    plan_id: PlanId
    steps: Tuple[SagaStepDef, ...]
    max_compensation_retries: int = 1


@data_type
@dataclass(frozen=True)
class SagaPayload:
    """Domain payload supplying account, currency, amount, SKU, quantity, and lease TTL."""

    account_id: str
    currency: str
    amount: int
    sku: str
    quantity: int
    ttl_ticks: int


@data_type
@dataclass(frozen=True)
class SagaBatchItem:
    """Single saga submission item inside an atomic batch."""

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
        """Execute one deterministic forward step or reverse-topological compensation step."""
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
# LAST_CLEANED: 2026-11-19T03:33:08Z
# LAST_CHANGED: 2026-11-19T03:38:13Z
# CHANGES:
# - [2026-11-19T03:38:13Z] [kind:new] [Lines: 1-2, 5-221] Delta: Implement saga_coord interface protocol, data types, and exceptions | Why: Realize low/saga_coord.pyi specification in lib/saga_coord.py
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl.py ===
"""Concrete distributed saga coordinator implementation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, get_singleton, singleton

from . import audit_journal, inventory_lock, ledger_vault, saga_coord

_TERMINAL_STATUSES = frozenset(
    {
        saga_coord.SagaStatus.COMPLETED,
        saga_coord.SagaStatus.COMPENSATED,
        saga_coord.SagaStatus.FAILED,
    }
)

_VALID_COMPENSATIONS: Dict[saga_coord.StepKind, Tuple[saga_coord.CompensationKind, ...]] = {
    saga_coord.StepKind.HOLD_FUNDS: (
        saga_coord.CompensationKind.RELEASE_HOLD,
        saga_coord.CompensationKind.NONE,
    ),
    saga_coord.StepKind.CAPTURE_FUNDS: (
        saga_coord.CompensationKind.REFUND_HOLD,
        saga_coord.CompensationKind.NONE,
    ),
    saga_coord.StepKind.RESERVE_STOCK: (
        saga_coord.CompensationKind.RELEASE_STOCK,
        saga_coord.CompensationKind.NONE,
    ),
    saga_coord.StepKind.COMMIT_STOCK: (saga_coord.CompensationKind.NONE,),
    saga_coord.StepKind.NOOP: (saga_coord.CompensationKind.NONE,),
}

_REQUIRED_TARGET_ACTION: Dict[saga_coord.StepKind, saga_coord.StepKind] = {
    saga_coord.StepKind.CAPTURE_FUNDS: saga_coord.StepKind.HOLD_FUNDS,
    saga_coord.StepKind.COMMIT_STOCK: saga_coord.StepKind.RESERVE_STOCK,
}


@dataclass
class _CompiledPlan:
    """Validated saga plan with precomputed step lookup and descendant graph."""

    plan: saga_coord.SagaPlan
    steps_by_id: Dict[saga_coord.StepId, saga_coord.SagaStepDef]
    descendants: Dict[saga_coord.StepId, Set[saga_coord.StepId]]


@dataclass
class _SagaRecord:
    """Mutable coordinator tracking record for a started saga instance."""

    saga_id: saga_coord.SagaId
    plan_id: saga_coord.PlanId
    idempotency_key: saga_coord.IdempotencyKey
    payload: saga_coord.SagaPayload
    status: saga_coord.SagaStatus
    completed_steps: List[saga_coord.StepId] = field(default_factory=list)
    compensated_steps: List[saga_coord.StepId] = field(default_factory=list)


def _is_valid_payload(payload: saga_coord.SagaPayload) -> bool:
    """Return True when all payload identifiers are non-empty and quantities positive."""
    return (
        payload.account_id != ""
        and payload.currency != ""
        and payload.sku != ""
        and payload.amount > 0
        and payload.quantity > 0
        and payload.ttl_ticks > 0
    )


def _compile_plan(plan: saga_coord.SagaPlan) -> _CompiledPlan:
    """Validate DAG acyclicity and action-compensation-target pairings for a plan."""
    if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
        raise saga_coord.InvalidPlanError(
            f"Plan {plan.plan_id} must have steps and non-negative retries"
        )

    steps_by_id: Dict[saga_coord.StepId, saga_coord.SagaStepDef] = {}
    for step in plan.steps:
        if step.step_id in steps_by_id:
            raise saga_coord.InvalidPlanError(f"Duplicate step_id {step.step_id} in plan {plan.plan_id}")
        steps_by_id[step.step_id] = step

    dependents: Dict[saga_coord.StepId, List[saga_coord.StepId]] = {
        step.step_id: [] for step in plan.steps
    }
    in_degree: Dict[saga_coord.StepId, int] = {}
    for step in plan.steps:
        unique_deps = set(step.depends_on)
        for dep in unique_deps:
            if dep not in steps_by_id:
                raise saga_coord.InvalidPlanError(
                    f"Unknown dependency {dep} for step {step.step_id}"
                )
            dependents[dep].append(step.step_id)
        in_degree[step.step_id] = len(unique_deps)

    queue: deque[saga_coord.StepId] = deque(
        step.step_id for step in plan.steps if in_degree[step.step_id] == 0
    )
    topo_order: List[saga_coord.StepId] = []
    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for child in dependents[current]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                queue.append(child)

    if len(topo_order) != len(plan.steps):
        raise saga_coord.InvalidPlanError(f"Cyclic dependency detected in plan {plan.plan_id}")

    ancestors: Dict[saga_coord.StepId, Set[saga_coord.StepId]] = {}
    for sid in topo_order:
        step_ancestors: Set[saga_coord.StepId] = set()
        for dep in steps_by_id[sid].depends_on:
            step_ancestors.add(dep)
            step_ancestors.update(ancestors[dep])
        ancestors[sid] = step_ancestors

    descendants: Dict[saga_coord.StepId, Set[saga_coord.StepId]] = {}
    for sid in reversed(topo_order):
        step_descendants: Set[saga_coord.StepId] = set()
        for child in dependents[sid]:
            step_descendants.add(child)
            step_descendants.update(descendants[child])
        descendants[sid] = step_descendants

    for step in plan.steps:
        if step.compensation not in _VALID_COMPENSATIONS[step.action]:
            raise saga_coord.InvalidPlanError(
                f"Incompatible compensation {step.compensation.value} for action {step.action.value}"
            )
        required_target = _REQUIRED_TARGET_ACTION.get(step.action)
        if required_target is None:
            if step.target_step is not None:
                raise saga_coord.InvalidPlanError(
                    f"Step {step.step_id} with action {step.action.value} must not set target_step"
                )
        else:
            if (
                step.target_step is None
                or step.target_step not in ancestors[step.step_id]
                or steps_by_id[step.target_step].action != required_target
            ):
                raise saga_coord.InvalidPlanError(
                    f"Step {step.step_id} has invalid target_step {step.target_step}"
                )

    return _CompiledPlan(plan=plan, steps_by_id=steps_by_id, descendants=descendants)


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """Concrete distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    def __init__(self) -> None:
        self._plans: Dict[saga_coord.PlanId, _CompiledPlan] = {}
        self._sagas: Dict[saga_coord.SagaId, _SagaRecord] = {}
        self._idempotency_index: Dict[
            saga_coord.IdempotencyKey,
            Tuple[saga_coord.SagaId, saga_coord.PlanId, saga_coord.SagaPayload],
        ] = {}

    @override
    @operation
    def register_saga_plan(self, plan: saga_coord.SagaPlan) -> None:
        """Validate and register a saga DAG plan."""
        if plan.plan_id in self._plans:
            raise saga_coord.DuplicatePlanError(f"Plan already registered: {plan.plan_id}")
        compiled = _compile_plan(plan)
        self._plans[plan.plan_id] = compiled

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
            raise saga_coord.UnknownPlanError(f"Unknown plan: {plan_id}")
        if not _is_valid_payload(payload):
            raise saga_coord.InvalidPayloadError(f"Invalid payload for saga {saga_id}")

        existing_binding = self._idempotency_index.get(idempotency_key)
        if existing_binding is not None:
            bound_saga_id, bound_plan_id, bound_payload = existing_binding
            if (
                bound_saga_id != saga_id
                or bound_plan_id != plan_id
                or bound_payload != payload
            ):
                raise saga_coord.IdempotencyConflictError(
                    f"Idempotency key conflict for {idempotency_key}"
                )
            return self._sagas[saga_id].status

        if saga_id in self._sagas:
            raise saga_coord.DuplicateSagaError(f"Saga already exists: {saga_id}")

        self._append_journal_event(
            saga_id=saga_id,
            event_id=audit_journal.EventId(f"{saga_id}:started:{idempotency_key}"),
            kind=audit_journal.JournalEventKind.SAGA_STARTED,
            step_id="",
            detail=f"plan={plan_id}",
        )

        record = _SagaRecord(
            saga_id=saga_id,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            status=saga_coord.SagaStatus.PENDING,
        )
        self._sagas[saga_id] = record
        self._idempotency_index[idempotency_key] = (saga_id, plan_id, payload)
        return saga_coord.SagaStatus.PENDING

    @override
    @operation
    def step_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Execute one deterministic forward step or reverse-topological compensation step."""
        record = self._require_active_saga(saga_id)
        compiled = self._plans[record.plan_id]

        if record.status == saga_coord.SagaStatus.COMPENSATING:
            return self._step_compensation(record, compiled)

        return self._step_forward(record, compiled)

    @override
    @operation
    def run_to_completion(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Advance forward execution and any triggered compensations to a terminal status."""
        self._require_active_saga(saga_id)
        status = self._sagas[saga_id].status
        while status not in _TERMINAL_STATUSES:
            status = self.step_saga(saga_id)
        return status

    @override
    @operation
    def recover_saga(self, saga_id: saga_coord.SagaId) -> saga_coord.SagaStatus:
        """Reconcile saga state from AuditJournal and drive to a consistent status."""
        if saga_id not in self._sagas:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        record = self._sagas[saga_id]
        compiled = self._plans[record.plan_id]

        journal = get_singleton(audit_journal.AuditJournal)
        try:
            events = journal.read_saga_events(str(saga_id))
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

        completed: List[saga_coord.StepId] = []
        completed_set: Set[saga_coord.StepId] = set()
        compensated: List[saga_coord.StepId] = []
        compensated_set: Set[saga_coord.StepId] = set()
        failed_steps: Set[saga_coord.StepId] = set()
        terminated_event: Optional[audit_journal.JournalEvent] = None

        for ev in events:
            if ev.kind == audit_journal.JournalEventKind.STEP_COMPLETED:
                sid = saga_coord.StepId(ev.step_id)
                if sid not in completed_set:
                    completed_set.add(sid)
                    completed.append(sid)
            elif ev.kind == audit_journal.JournalEventKind.STEP_COMPENSATED:
                sid = saga_coord.StepId(ev.step_id)
                if sid not in compensated_set:
                    compensated_set.add(sid)
                    compensated.append(sid)
            elif ev.kind == audit_journal.JournalEventKind.STEP_FAILED:
                failed_steps.add(saga_coord.StepId(ev.step_id))
            elif ev.kind == audit_journal.JournalEventKind.SAGA_TERMINATED:
                terminated_event = ev

        record.completed_steps = completed
        record.compensated_steps = compensated

        compensation_failed = any(sid in completed_set for sid in failed_steps)

        if terminated_event is not None:
            if (
                terminated_event.detail == saga_coord.SagaStatus.FAILED.value
                or compensation_failed
            ):
                record.status = saga_coord.SagaStatus.FAILED
            elif (
                failed_steps
                or terminated_event.detail == saga_coord.SagaStatus.COMPENSATED.value
            ):
                record.status = saga_coord.SagaStatus.COMPENSATED
            else:
                record.status = saga_coord.SagaStatus.COMPLETED
            return record.status

        if compensation_failed:
            self._mark_journal_terminal(saga_id, saga_coord.SagaStatus.FAILED)
            record.status = saga_coord.SagaStatus.FAILED
            return saga_coord.SagaStatus.FAILED

        if failed_steps or record.status == saga_coord.SagaStatus.COMPENSATING:
            if not self._pending_compensation_steps(compiled, record):
                self._mark_journal_terminal(saga_id, saga_coord.SagaStatus.COMPENSATED)
                record.status = saga_coord.SagaStatus.COMPENSATED
                return saga_coord.SagaStatus.COMPENSATED
            record.status = saga_coord.SagaStatus.COMPENSATING
            return self.run_to_completion(saga_id)

        if len(completed) == len(compiled.plan.steps):
            self._mark_journal_terminal(saga_id, saga_coord.SagaStatus.COMPLETED)
            record.status = saga_coord.SagaStatus.COMPLETED
            return saga_coord.SagaStatus.COMPLETED

        record.status = (
            saga_coord.SagaStatus.RUNNING if completed else saga_coord.SagaStatus.PENDING
        )
        return self.run_to_completion(saga_id)

    @override
    @operation
    def submit_saga_batch(
        self,
        requests: Sequence[saga_coord.SagaBatchItem],
    ) -> Tuple[saga_coord.SagaStatus, ...]:
        """Atomically validate and start a batch of saga requests."""
        if len(requests) == 0:
            raise saga_coord.InvalidBatchError("Batch requests must not be empty")

        seen_sagas: Set[saga_coord.SagaId] = set()
        seen_keys: Set[saga_coord.IdempotencyKey] = set()
        for item in requests:
            if item.saga_id in seen_sagas or item.idempotency_key in seen_keys:
                raise saga_coord.InvalidBatchError(
                    "Batch contains duplicate saga_id or idempotency_key"
                )
            seen_sagas.add(item.saga_id)
            seen_keys.add(item.idempotency_key)

        for item in requests:
            if item.plan_id not in self._plans:
                raise saga_coord.UnknownPlanError(f"Unknown plan: {item.plan_id}")

        for item in requests:
            if not _is_valid_payload(item.payload):
                raise saga_coord.InvalidPayloadError(
                    f"Invalid payload for saga {item.saga_id}"
                )

        existing_statuses: Dict[saga_coord.SagaId, saga_coord.SagaStatus] = {}
        for item in requests:
            existing_binding = self._idempotency_index.get(item.idempotency_key)
            if existing_binding is not None:
                bound_saga_id, bound_plan_id, bound_payload = existing_binding
                if (
                    bound_saga_id != item.saga_id
                    or bound_plan_id != item.plan_id
                    or bound_payload != item.payload
                ):
                    raise saga_coord.IdempotencyConflictError(
                        f"Idempotency key conflict for {item.idempotency_key}"
                    )
                existing_statuses[item.saga_id] = self._sagas[item.saga_id].status
            elif item.saga_id in self._sagas:
                raise saga_coord.DuplicateSagaError(f"Saga already exists: {item.saga_id}")

        staged: List[_SagaRecord] = []
        for item in requests:
            if item.saga_id in existing_statuses:
                continue
            self._append_journal_event(
                saga_id=item.saga_id,
                event_id=audit_journal.EventId(
                    f"{item.saga_id}:started:{item.idempotency_key}"
                ),
                kind=audit_journal.JournalEventKind.SAGA_STARTED,
                step_id="",
                detail=f"plan={item.plan_id}",
            )
            staged.append(
                _SagaRecord(
                    saga_id=item.saga_id,
                    plan_id=item.plan_id,
                    idempotency_key=item.idempotency_key,
                    payload=item.payload,
                    status=saga_coord.SagaStatus.PENDING,
                )
            )

        for record in staged:
            self._sagas[record.saga_id] = record
            self._idempotency_index[record.idempotency_key] = (
                record.saga_id,
                record.plan_id,
                record.payload,
            )

        return tuple(
            existing_statuses.get(item.saga_id, saga_coord.SagaStatus.PENDING)
            for item in requests
        )

    @override
    @test_only
    @operation
    def saga_status(self, saga_id: saga_coord.SagaId) -> Optional[saga_coord.SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        record = self._sagas.get(saga_id)
        return None if record is None else record.status

    @override
    @test_only
    @operation
    def completed_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        record = self._sagas.get(saga_id)
        return () if record is None else tuple(record.completed_steps)

    @override
    @test_only
    @operation
    def compensated_steps(self, saga_id: saga_coord.SagaId) -> Tuple[saga_coord.StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        record = self._sagas.get(saga_id)
        return () if record is None else tuple(record.compensated_steps)

    @override
    @test_only
    @operation
    def active_saga_ids(self) -> Tuple[saga_coord.SagaId, ...]:
        """Return tuple of non-terminal SagaIds in ascending order."""
        active = [
            sid
            for sid, record in self._sagas.items()
            if record.status not in _TERMINAL_STATUSES
        ]
        active.sort(key=lambda sid: str(sid))
        return tuple(active)

    @override
    @test_only
    @operation
    def plan_exists(self, plan_id: saga_coord.PlanId) -> bool:
        """Return True when plan_id is registered."""
        return plan_id in self._plans

    def _require_active_saga(self, saga_id: saga_coord.SagaId) -> _SagaRecord:
        """Return active saga record or raise UnknownSagaError / SagaTerminalError."""
        record = self._sagas.get(saga_id)
        if record is None:
            raise saga_coord.UnknownSagaError(f"Unknown saga: {saga_id}")
        if record.status in _TERMINAL_STATUSES:
            raise saga_coord.SagaTerminalError(
                f"Saga {saga_id} is already terminal: {record.status.value}"
            )
        return record

    def _append_journal_event(
        self,
        saga_id: saga_coord.SagaId,
        event_id: audit_journal.EventId,
        kind: audit_journal.JournalEventKind,
        step_id: str,
        detail: str,
    ) -> None:
        """Append an event to AuditJournal, translating JournalIOException."""
        journal = get_singleton(audit_journal.AuditJournal)
        try:
            journal.append_event(str(saga_id), event_id, kind, step_id, detail)
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

    def _mark_journal_terminal(
        self,
        saga_id: saga_coord.SagaId,
        terminal_status: saga_coord.SagaStatus,
    ) -> None:
        """Seal saga_id terminal in AuditJournal, translating JournalIOException."""
        journal = get_singleton(audit_journal.AuditJournal)
        try:
            journal.mark_terminal(
                str(saga_id),
                audit_journal.EventId(f"{saga_id}:terminated"),
                terminal_status.value,
            )
        except audit_journal.JournalIOException as exc:
            raise saga_coord.CoordinatorIOException(str(exc)) from exc

    def _step_forward(
        self,
        record: _SagaRecord,
        compiled: _CompiledPlan,
    ) -> saga_coord.SagaStatus:
        """Execute the lexicographically smallest ready forward step."""
        completed_set = set(record.completed_steps)
        ready_steps = [
            step
            for step in compiled.plan.steps
            if step.step_id not in completed_set
            and all(dep in completed_set for dep in step.depends_on)
        ]
        next_step = min(ready_steps, key=lambda s: str(s.step_id))

        try:
            self._dispatch_forward_action(record.saga_id, record.payload, next_step)
        except (
            ledger_vault.LedgerVaultError,
            ledger_vault.VaultUnavailableException,
            inventory_lock.InventoryLockError,
            inventory_lock.LockTimeoutException,
        ) as exc:
            self._append_journal_event(
                saga_id=record.saga_id,
                event_id=audit_journal.EventId(
                    f"{record.saga_id}:step_failed:{next_step.step_id}"
                ),
                kind=audit_journal.JournalEventKind.STEP_FAILED,
                step_id=str(next_step.step_id),
                detail=str(exc),
            )
            if self._pending_compensation_steps(compiled, record):
                record.status = saga_coord.SagaStatus.COMPENSATING
                return saga_coord.SagaStatus.COMPENSATING
            self._mark_journal_terminal(record.saga_id, saga_coord.SagaStatus.COMPENSATED)
            record.status = saga_coord.SagaStatus.COMPENSATED
            return saga_coord.SagaStatus.COMPENSATED

        self._append_journal_event(
            saga_id=record.saga_id,
            event_id=audit_journal.EventId(
                f"{record.saga_id}:step_completed:{next_step.step_id}"
            ),
            kind=audit_journal.JournalEventKind.STEP_COMPLETED,
            step_id=str(next_step.step_id),
            detail=next_step.action.value,
        )
        record.completed_steps.append(next_step.step_id)

        if len(record.completed_steps) == len(compiled.plan.steps):
            self._mark_journal_terminal(record.saga_id, saga_coord.SagaStatus.COMPLETED)
            record.status = saga_coord.SagaStatus.COMPLETED
            return saga_coord.SagaStatus.COMPLETED

        record.status = saga_coord.SagaStatus.RUNNING
        return saga_coord.SagaStatus.RUNNING

    def _dispatch_forward_action(
        self,
        saga_id: saga_coord.SagaId,
        payload: saga_coord.SagaPayload,
        step: saga_coord.SagaStepDef,
    ) -> None:
        """Invoke the collaborator operation for a single forward saga step."""
        if step.action == saga_coord.StepKind.HOLD_FUNDS:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.hold(
                ledger_vault.HoldId(f"{saga_id}:{step.step_id}"),
                ledger_vault.AccountId(payload.account_id),
                ledger_vault.CurrencyCode(payload.currency),
                payload.amount,
            )
        elif step.action == saga_coord.StepKind.CAPTURE_FUNDS:
            assert step.target_step is not None
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.capture(ledger_vault.HoldId(f"{saga_id}:{step.target_step}"))
        elif step.action == saga_coord.StepKind.RESERVE_STOCK:
            lock = get_singleton(inventory_lock.InventoryLock)
            lock.reserve(
                inventory_lock.LeaseId(f"{saga_id}:{step.step_id}"),
                inventory_lock.SkuId(payload.sku),
                payload.quantity,
                payload.ttl_ticks,
            )
        elif step.action == saga_coord.StepKind.COMMIT_STOCK:
            assert step.target_step is not None
            lock = get_singleton(inventory_lock.InventoryLock)
            lock.commit(inventory_lock.LeaseId(f"{saga_id}:{step.target_step}"))

    def _pending_compensation_steps(
        self,
        compiled: _CompiledPlan,
        record: _SagaRecord,
    ) -> List[saga_coord.SagaStepDef]:
        """Return completed steps still requiring compensation, excluding superseded holds."""
        completed_set = set(record.completed_steps)
        compensated_set = set(record.compensated_steps)
        refunded_hold_steps: Set[saga_coord.StepId] = {
            step.target_step
            for sid in record.compensated_steps
            for step in (compiled.steps_by_id[sid],)
            if step.action == saga_coord.StepKind.CAPTURE_FUNDS
            and step.compensation == saga_coord.CompensationKind.REFUND_HOLD
            and step.target_step is not None
        }
        pending: List[saga_coord.SagaStepDef] = []
        for sid in reversed(record.completed_steps):
            if sid in compensated_set:
                continue
            step = compiled.steps_by_id[sid]
            if step.compensation == saga_coord.CompensationKind.NONE:
                continue
            if (
                step.action == saga_coord.StepKind.HOLD_FUNDS
                and sid in refunded_hold_steps
                and sid in completed_set
            ):
                continue
            pending.append(step)
        return pending

    def _step_compensation(
        self,
        record: _SagaRecord,
        compiled: _CompiledPlan,
    ) -> saga_coord.SagaStatus:
        """Execute one reverse-topological compensation step with bounded retries."""
        pending = self._pending_compensation_steps(compiled, record)
        pending_ids = {step.step_id for step in pending}
        ready = [
            step
            for step in pending
            if not (compiled.descendants[step.step_id] & pending_ids)
        ]
        # Reverse completion order (already ordered in pending) breaks ties deterministically.
        target_step = ready[0]

        max_attempts = 1 + compiled.plan.max_compensation_retries
        last_exc: Optional[Exception] = None
        for _ in range(max_attempts):
            try:
                self._dispatch_compensation_action(record.saga_id, target_step)
                last_exc = None
                break
            except (
                ledger_vault.VaultUnavailableException,
                inventory_lock.LockTimeoutException,
            ) as exc:
                last_exc = exc
            except (
                ledger_vault.LedgerVaultError,
                inventory_lock.InventoryLockError,
            ) as exc:
                last_exc = exc
                break

        if last_exc is not None:
            self._append_journal_event(
                saga_id=record.saga_id,
                event_id=audit_journal.EventId(
                    f"{record.saga_id}:comp_failed:{target_step.step_id}"
                ),
                kind=audit_journal.JournalEventKind.STEP_FAILED,
                step_id=str(target_step.step_id),
                detail=str(last_exc),
            )
            self._mark_journal_terminal(record.saga_id, saga_coord.SagaStatus.FAILED)
            record.status = saga_coord.SagaStatus.FAILED
            return saga_coord.SagaStatus.FAILED

        self._append_journal_event(
            saga_id=record.saga_id,
            event_id=audit_journal.EventId(
                f"{record.saga_id}:step_compensated:{target_step.step_id}"
            ),
            kind=audit_journal.JournalEventKind.STEP_COMPENSATED,
            step_id=str(target_step.step_id),
            detail=target_step.compensation.value,
        )
        record.compensated_steps.append(target_step.step_id)

        if not self._pending_compensation_steps(compiled, record):
            self._mark_journal_terminal(record.saga_id, saga_coord.SagaStatus.COMPENSATED)
            record.status = saga_coord.SagaStatus.COMPENSATED
            return saga_coord.SagaStatus.COMPENSATED

        return saga_coord.SagaStatus.COMPENSATING

    def _dispatch_compensation_action(
        self,
        saga_id: saga_coord.SagaId,
        step: saga_coord.SagaStepDef,
    ) -> None:
        """Invoke the collaborator operation for a single compensating saga step."""
        if step.compensation == saga_coord.CompensationKind.RELEASE_HOLD:
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.release(ledger_vault.HoldId(f"{saga_id}:{step.step_id}"))
        elif step.compensation == saga_coord.CompensationKind.REFUND_HOLD:
            assert step.target_step is not None
            vault = get_singleton(ledger_vault.LedgerVault)
            vault.refund(ledger_vault.HoldId(f"{saga_id}:{step.target_step}"))
        else:
            lock = get_singleton(inventory_lock.InventoryLock)
            lock.release(inventory_lock.LeaseId(f"{saga_id}:{step.step_id}"))

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T03:50:43Z
# LAST_CHANGED: 2026-11-19T03:38:18Z
# CHANGES:
# - [2026-11-19T03:38:18Z] [kind:new] [Lines: 1-2, 5-710] Delta: Implement SagaCoordinatorImpl singleton with DAG validation, idempotency, compensation, batching, and recovery | Why: Realize low/saga_coord_impl.pyi contracts orchestrating vault, inventory, and audit journal
# COVERAGE_AUDIT: 2026-11-19T03:50:43Z
# QA_AUDIT: 2026-11-19T03:50:14Z
# --- END AUTOFAB METADATA ---

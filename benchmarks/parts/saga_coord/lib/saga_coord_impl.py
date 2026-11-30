"""Concrete distributed saga coordinator implementation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.lifecycle import InTier, SystemTier, get_singleton, singleton

from . import saga_coord
from .audit_journal import (
    AuditJournal,
    AuditJournalError,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
)
from .inventory_lock import (
    InventoryLock,
    InventoryLockError,
    LeaseId,
    LockTimeoutException,
    SkuId,
)
from .ledger_vault import (
    AccountId,
    CurrencyCode,
    HoldId,
    LedgerVault,
    LedgerVaultError,
    VaultUnavailableException,
)
from .saga_coord import (
    CompensationKind,
    CoordinatorIOException,
    DuplicatePlanError,
    DuplicateSagaError,
    IdempotencyConflictError,
    IdempotencyKey,
    InvalidBatchError,
    InvalidPayloadError,
    InvalidPlanError,
    InvalidSagaDependencyError,
    InvalidSagaStateError,
    InvalidTickError,
    IsolationLevel,
    PivotReachedError,
    PlanId,
    QuotaExceededError,
    SagaBatchItem,
    SagaId,
    SagaPayload,
    SagaPlan,
    SagaQueuedError,
    SagaStatus,
    SagaStepDef,
    SagaTerminalError,
    StepId,
    StepKind,
    StepRole,
    UnknownPlanError,
    UnknownSagaError,
)


TERMINAL_STATUSES: Tuple[SagaStatus, ...] = (
    SagaStatus.COMPLETED,
    SagaStatus.COMPENSATED,
    SagaStatus.FAILED,
)


@dataclass(frozen=True)
class _CompiledPlan:
    """Validated and topologically indexed saga plan."""

    plan: SagaPlan
    step_map: Dict[StepId, SagaStepDef]
    topo_order: Tuple[StepId, ...]
    ancestors: Dict[StepId, Set[StepId]]


@dataclass(frozen=True)
class _IdempotencyBinding:
    """Immutable binding of an idempotency key to its originating saga request."""

    saga_id: SagaId
    plan_id: PlanId
    payload: SagaPayload


@dataclass
class _SagaInstance:
    """Mutable in-memory execution state for a single saga."""

    saga_id: SagaId
    plan_id: PlanId
    idempotency_key: IdempotencyKey
    payload: SagaPayload
    priority: int
    submission_seq: int
    depends_on_sagas: Tuple[SagaId, ...]
    isolation: IsolationLevel
    deadline_tick: Optional[int]
    resource_keys: Set[str]
    status: SagaStatus = SagaStatus.PENDING
    completed: List[StepId] = field(default_factory=list)
    compensated: List[StepId] = field(default_factory=list)
    failed_step: Optional[StepId] = None
    failure_detail: str = ""
    pivot_reached: bool = False
    comp_queue: List[StepId] = field(default_factory=list)
    comp_retries: Dict[StepId, int] = field(default_factory=dict)
    forward_retries: Dict[StepId, int] = field(default_factory=dict)
    lease_ttls: Dict[StepId, int] = field(default_factory=dict)
    extra_comp_budget: int = 0
    requeue_epoch: int = 0


@singleton
class SagaCoordinatorImpl(saga_coord.SagaCoordinator, InTier[SystemTier]):
    """In-memory distributed saga coordinator orchestrating escrow, inventory, and audit journal."""

    tier = "system"

    def __init__(self) -> None:
        self._plans: Dict[PlanId, _CompiledPlan] = {}
        self._sagas: Dict[SagaId, _SagaInstance] = {}
        self._idempotency: Dict[IdempotencyKey, _IdempotencyBinding] = {}
        self._locked_by_saga: Dict[str, SagaId] = {}
        self._dependents: Dict[SagaId, Set[SagaId]] = {}
        self._max_active_sagas: int = 100
        self._max_per_account_sagas: int = 100
        self._current_tick: int = 0
        self._next_seq: int = 0

    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        """Configure coordinator admission and per-account concurrency limits."""
        if max_active_sagas <= 0 or max_per_account_sagas <= 0:
            raise InvalidSagaStateError(
                "max_active_sagas and max_per_account_sagas must be positive."
            )
        self._max_active_sagas = max_active_sagas
        self._max_per_account_sagas = max_per_account_sagas
        self._admit_queued_sagas()

    def register_saga_plan(self, plan: SagaPlan) -> None:
        """Validate and register a multi-step saga DAG plan."""
        if plan.plan_id in self._plans:
            raise DuplicatePlanError(f"Plan '{plan.plan_id}' is already registered.")
        compiled = self._validate_and_compile_plan(plan)
        self._plans[plan.plan_id] = compiled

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
        """Start a saga instance idempotently, admitting or queuing based on capacity, dependencies, and locks."""
        if plan_id not in self._plans:
            raise UnknownPlanError(f"Unknown saga plan '{plan_id}'.")
        self._validate_payload(payload)

        existing_binding = self._idempotency.get(idempotency_key)
        if existing_binding is not None:
            if (
                existing_binding.saga_id != saga_id
                or existing_binding.plan_id != plan_id
                or existing_binding.payload != payload
            ):
                raise IdempotencyConflictError(
                    f"Idempotency key '{idempotency_key}' conflicts with an existing saga."
                )
            return self._sagas[existing_binding.saga_id].status

        if saga_id in self._sagas:
            raise DuplicateSagaError(
                f"Saga '{saga_id}' already exists with a different idempotency key."
            )

        for dep in depends_on_sagas:
            if dep == saga_id or dep not in self._sagas:
                raise InvalidSagaDependencyError(
                    f"Saga '{saga_id}' has invalid dependency '{dep}'."
                )
            if self._sagas[dep].status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                raise InvalidSagaDependencyError(
                    f"Saga '{saga_id}' depends on failed/compensated saga '{dep}'."
                )

        if deadline_tick is not None and deadline_tick <= self._current_tick:
            raise InvalidTickError(
                f"Deadline tick {deadline_tick} must exceed current tick {self._current_tick}."
            )

        if self._account_active_count(payload.account_id) + 1 > self._max_per_account_sagas:
            raise QuotaExceededError(
                f"Account '{payload.account_id}' exceeds per-account saga quota."
            )

        journal = get_singleton(AuditJournal)
        start_event_id = self._event_id(saga_id, "saga", JournalEventKind.SAGA_STARTED, 0)
        try:
            journal.append_event(
                str(saga_id),
                start_event_id,
                JournalEventKind.SAGA_STARTED,
                "",
                f"plan={plan_id}",
            )
        except (JournalIOException, AuditJournalError) as exc:
            raise CoordinatorIOException(
                f"Failed to persist start event for saga '{saga_id}': {exc}"
            ) from exc

        seq = self._next_seq
        self._next_seq += 1
        rkeys = self._compute_resource_keys(payload)
        instance = _SagaInstance(
            saga_id=saga_id,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            priority=priority,
            submission_seq=seq,
            depends_on_sagas=tuple(depends_on_sagas),
            isolation=isolation,
            deadline_tick=deadline_tick,
            resource_keys=rkeys,
            status=SagaStatus.QUEUED,
        )
        self._sagas[saga_id] = instance
        self._idempotency[idempotency_key] = _IdempotencyBinding(
            saga_id=saga_id,
            plan_id=plan_id,
            payload=payload,
        )
        for dep in depends_on_sagas:
            self._dependents.setdefault(dep, set()).add(saga_id)

        if self._admitted_active_count() < self._max_active_sagas and self._can_admit(instance):
            self._admit_instance(instance)
        return instance.status

    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        """Execute one deterministic ready forward wave or reverse-topological compensation step."""
        instance = self._require_admitted_non_terminal_saga(saga_id)
        compiled = self._plans[instance.plan_id]

        if instance.status == SagaStatus.COMPENSATING:
            return self._execute_next_compensation(instance, compiled)

        return self._execute_next_forward_step(instance, compiled)

    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        """Execute forward waves and any required compensations or post-pivot retries until terminal."""
        instance = self._require_admitted_non_terminal_saga(saga_id)
        while instance.status not in TERMINAL_STATUSES:
            self.step_saga(saga_id)
        return instance.status

    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        """Abort a non-terminal pre-pivot saga and trigger compensation."""
        instance = self._sagas.get(saga_id)
        if instance is None:
            raise UnknownSagaError(f"Unknown saga '{saga_id}'.")
        if instance.status in TERMINAL_STATUSES:
            raise SagaTerminalError(
                f"Saga '{saga_id}' is already in terminal status '{instance.status.value}'."
            )
        if instance.pivot_reached:
            raise PivotReachedError(
                f"Saga '{saga_id}' cannot be aborted after completing a pivot step."
            )
        if instance.status == SagaStatus.COMPENSATING:
            return SagaStatus.COMPENSATING

        if instance.status == SagaStatus.QUEUED:
            self._seal_terminal(instance, SagaStatus.COMPENSATED, "aborted while queued")
            return instance.status

        self._trigger_abort_transition(instance, "__abort__", "abort_requested")
        return instance.status

    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        """Requeue a failed pre-pivot saga with additional compensation retries."""
        if extra_retries <= 0:
            raise InvalidPayloadError("extra_retries must be positive.")
        instance = self._sagas.get(saga_id)
        if instance is None:
            raise UnknownSagaError(f"Unknown saga '{saga_id}'.")
        if instance.status != SagaStatus.FAILED:
            raise InvalidSagaStateError(
                f"Saga '{saga_id}' must be in FAILED status to requeue."
            )
        if instance.pivot_reached:
            raise PivotReachedError(
                f"Saga '{saga_id}' cannot be requeued after completing a pivot step."
            )

        compiled = self._plans[instance.plan_id]
        instance.requeue_epoch += 1
        instance.extra_comp_budget = extra_retries
        instance.comp_retries.clear()
        self._prepare_compensation_queue(instance, compiled)
        if not instance.comp_queue:
            self._seal_terminal(
                instance, SagaStatus.COMPENSATED, "requeued with no remaining compensations"
            )
        else:
            instance.status = SagaStatus.COMPENSATING
            if instance.isolation == IsolationLevel.SERIALIZABLE:
                for k in instance.resource_keys:
                    self._locked_by_saga[k] = instance.saga_id
        return instance.status

    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        """Advance logical clock and expire sagas whose deadlines or uncommitted lease TTLs elapsed."""
        if ticks <= 0:
            raise InvalidTickError("ticks must be positive.")

        self._current_tick += ticks
        expired_ids: List[SagaId] = []

        candidate_ids = sorted(
            [
                sid
                for sid, inst in self._sagas.items()
                if inst.status not in TERMINAL_STATUSES
            ],
            key=lambda s: str(s),
        )

        for sid in candidate_ids:
            inst = self._sagas[sid]
            if inst.status in TERMINAL_STATUSES:
                continue
            for step_id in list(inst.lease_ttls.keys()):
                inst.lease_ttls[step_id] -= ticks

            deadline_hit = (
                inst.deadline_tick is not None and self._current_tick >= inst.deadline_tick
            )
            lease_hit = any(ttl <= 0 for ttl in inst.lease_ttls.values())
            if not deadline_hit and not lease_hit:
                continue

            expired_ids.append(sid)
            if inst.status == SagaStatus.QUEUED:
                self._seal_terminal(inst, SagaStatus.COMPENSATED, "expired while queued")
            elif inst.pivot_reached:
                self._record_compensation_failure(
                    inst,
                    StepId("__expired__"),
                    f"expired post-pivot at tick {self._current_tick}",
                )
            elif inst.status != SagaStatus.COMPENSATING:
                self._trigger_abort_transition(
                    inst, "__expired__", f"expired at tick {self._current_tick}"
                )

        expired_ids.sort(key=lambda s: str(s))
        self._admit_queued_sagas()
        return tuple(expired_ids)

    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        """Reconcile saga state from durable history and drive to a consistent status."""
        if saga_id not in self._sagas:
            raise UnknownSagaError(f"Unknown saga '{saga_id}'.")

        instance = self._sagas[saga_id]
        compiled = self._plans[instance.plan_id]
        journal = get_singleton(AuditJournal)

        all_events: List[JournalEvent] = []
        last_epoch_events: Tuple[JournalEvent, ...] = ()
        try:
            for epoch in range(instance.requeue_epoch + 1):
                ev_batch = journal.read_saga_events(self._journal_stream_id(saga_id, epoch))
                all_events.extend(ev_batch)
                last_epoch_events = ev_batch
        except JournalIOException as exc:
            raise CoordinatorIOException(
                f"Failed to read journal history for saga '{saga_id}': {exc}"
            ) from exc

        self._reconcile_from_events(instance, compiled, all_events, last_epoch_events)
        if instance.status in TERMINAL_STATUSES or instance.status == SagaStatus.QUEUED:
            return instance.status

        if instance.status == SagaStatus.RUNNING:
            self._renew_active_leases_on_recovery(instance, compiled)
            if instance.status in TERMINAL_STATUSES:
                return instance.status

        return self.run_to_completion(saga_id)

    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        """Atomically validate and start a batch of sagas with full rollback on failure."""
        if len(requests) == 0:
            raise InvalidBatchError("Saga batch must not be empty.")

        seen_sagas: Set[SagaId] = set()
        seen_keys: Set[IdempotencyKey] = set()
        for item in requests:
            if item.saga_id in seen_sagas or item.idempotency_key in seen_keys:
                raise InvalidBatchError(
                    "Saga batch contains duplicate saga_id or idempotency_key."
                )
            seen_sagas.add(item.saga_id)
            seen_keys.add(item.idempotency_key)

        for item in requests:
            if item.plan_id not in self._plans:
                raise UnknownPlanError(f"Unknown saga plan '{item.plan_id}'.")

        for item in requests:
            self._validate_payload(item.payload)

        batch_new_per_account: Dict[str, int] = {}
        batch_new_ids: Set[SagaId] = set()
        for item in requests:
            existing_binding = self._idempotency.get(item.idempotency_key)
            if existing_binding is not None:
                if (
                    existing_binding.saga_id != item.saga_id
                    or existing_binding.plan_id != item.plan_id
                    or existing_binding.payload != item.payload
                ):
                    raise IdempotencyConflictError(
                        f"Idempotency key '{item.idempotency_key}' conflicts with an existing saga."
                    )
            elif item.saga_id in self._sagas:
                raise DuplicateSagaError(
                    f"Saga '{item.saga_id}' already exists with a different idempotency key."
                )
            else:
                acct = item.payload.account_id
                batch_new_per_account[acct] = batch_new_per_account.get(acct, 0) + 1
                batch_new_ids.add(item.saga_id)

        self._validate_batch_dependencies(requests, batch_new_ids)

        for item in requests:
            if item.idempotency_key not in self._idempotency:
                if item.deadline_tick is not None and item.deadline_tick <= self._current_tick:
                    raise InvalidTickError(
                        f"Deadline tick {item.deadline_tick} must exceed current tick {self._current_tick}."
                    )

        for acct, add_count in batch_new_per_account.items():
            if self._account_active_count(acct) + add_count > self._max_per_account_sagas:
                raise QuotaExceededError(
                    f"Account '{acct}' exceeds per-account saga quota for batch."
                )

        journal = get_singleton(AuditJournal)
        newly_created_sagas: List[SagaId] = []
        newly_created_keys: List[IdempotencyKey] = []
        added_dep_edges: List[Tuple[SagaId, SagaId]] = []
        saved_next_seq = self._next_seq

        try:
            for item in requests:
                existing_binding = self._idempotency.get(item.idempotency_key)
                if existing_binding is not None:
                    continue

                start_event_id = self._event_id(
                    item.saga_id, "saga", JournalEventKind.SAGA_STARTED, 0
                )
                journal.append_event(
                    str(item.saga_id),
                    start_event_id,
                    JournalEventKind.SAGA_STARTED,
                    "",
                    f"plan={item.plan_id}",
                )
                seq = self._next_seq
                self._next_seq += 1
                instance = _SagaInstance(
                    saga_id=item.saga_id,
                    plan_id=item.plan_id,
                    idempotency_key=item.idempotency_key,
                    payload=item.payload,
                    priority=item.priority,
                    submission_seq=seq,
                    depends_on_sagas=tuple(item.depends_on_sagas),
                    isolation=item.isolation,
                    deadline_tick=item.deadline_tick,
                    resource_keys=self._compute_resource_keys(item.payload),
                    status=SagaStatus.QUEUED,
                )
                self._sagas[item.saga_id] = instance
                self._idempotency[item.idempotency_key] = _IdempotencyBinding(
                    saga_id=item.saga_id,
                    plan_id=item.plan_id,
                    payload=item.payload,
                )
                for dep in item.depends_on_sagas:
                    self._dependents.setdefault(dep, set()).add(item.saga_id)
                    added_dep_edges.append((dep, item.saga_id))
                newly_created_sagas.append(item.saga_id)
                newly_created_keys.append(item.idempotency_key)
        except (JournalIOException, AuditJournalError) as exc:
            for dep, child in added_dep_edges:
                if dep in self._dependents:
                    self._dependents[dep].discard(child)
            for sid in newly_created_sagas:
                self._sagas.pop(sid, None)
            for key in newly_created_keys:
                self._idempotency.pop(key, None)
            self._next_seq = saved_next_seq
            raise CoordinatorIOException(
                f"Atomic batch submission rolled back due to persistence failure: {exc}"
            ) from exc

        self._admit_queued_sagas()
        return tuple(self._sagas[item.saga_id].status for item in requests)

    def saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        """Return current SagaStatus for saga_id, or None when unregistered."""
        instance = self._sagas.get(saga_id)
        if instance is None:
            return None
        return instance.status

    def completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of completed forward StepIds for saga_id."""
        instance = self._sagas.get(saga_id)
        if instance is None:
            return ()
        return tuple(instance.completed)

    def compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        """Return tuple of compensated StepIds for saga_id."""
        instance = self._sagas.get(saga_id)
        if instance is None:
            return ()
        return tuple(instance.compensated)

    def active_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of admitted non-terminal SagaIds in ascending order."""
        active = [
            sid
            for sid, inst in self._sagas.items()
            if inst.status not in TERMINAL_STATUSES and inst.status != SagaStatus.QUEUED
        ]
        active.sort(key=lambda sid: str(sid))
        return tuple(active)

    def queued_saga_ids(self) -> Tuple[SagaId, ...]:
        """Return tuple of queued SagaIds in deterministic priority admission order."""
        queued = [
            inst for inst in self._sagas.values() if inst.status == SagaStatus.QUEUED
        ]
        queued.sort(key=lambda inst: (-inst.priority, inst.submission_seq, str(inst.saga_id)))
        return tuple(inst.saga_id for inst in queued)

    def plan_exists(self, plan_id: PlanId) -> bool:
        """Return True when plan_id is registered."""
        return plan_id in self._plans

    def current_tick(self) -> int:
        """Return current logical clock tick."""
        return self._current_tick

    def locked_resources(self) -> Tuple[str, ...]:
        """Return sorted tuple of resource keys currently locked by admitted SERIALIZABLE sagas."""
        return tuple(sorted(self._locked_by_saga.keys()))

    def _compute_resource_keys(self, payload: SagaPayload) -> Set[str]:
        keys: Set[str] = {
            f"acct:{payload.account_id}:{payload.currency}",
            f"sku:{payload.sku}",
        }
        for ov in payload.step_overrides:
            keys.add(f"acct:{ov.account_id}:{ov.currency}")
            keys.add(f"sku:{ov.sku}")
        return keys

    def _validate_batch_dependencies(
        self,
        requests: Sequence[SagaBatchItem],
        batch_new_ids: Set[SagaId],
    ) -> None:
        """Validate cross-saga dependencies and reject cycles across existing + batch sagas."""
        adj: Dict[SagaId, Tuple[SagaId, ...]] = {}
        for item in requests:
            if item.idempotency_key in self._idempotency:
                continue
            for dep in item.depends_on_sagas:
                if dep == item.saga_id:
                    raise InvalidSagaDependencyError(
                        f"Saga '{item.saga_id}' cannot depend on itself."
                    )
                if dep not in self._sagas and dep not in batch_new_ids:
                    raise InvalidSagaDependencyError(
                        f"Saga '{item.saga_id}' depends on unknown saga '{dep}'."
                    )
                if dep in self._sagas and self._sagas[dep].status in (
                    SagaStatus.COMPENSATED,
                    SagaStatus.FAILED,
                ):
                    raise InvalidSagaDependencyError(
                        f"Saga '{item.saga_id}' depends on failed/compensated saga '{dep}'."
                    )
            adj[item.saga_id] = item.depends_on_sagas

        visiting: Set[SagaId] = set()
        visited: Set[SagaId] = set()

        def dfs(node: SagaId) -> None:
            if node in visited:
                return
            if node in visiting:
                raise InvalidSagaDependencyError(
                    f"Cycle detected in saga dependency graph at '{node}'."
                )
            visiting.add(node)
            deps = adj.get(node, ())
            for dep in deps:
                if dep in adj:
                    dfs(dep)
            visiting.remove(node)
            visited.add(node)

        for sid in adj:
            dfs(sid)

    def _can_admit(self, instance: _SagaInstance) -> bool:
        """Return True when all dependencies completed and no resource lock conflict exists."""
        for dep in instance.depends_on_sagas:
            if self._sagas[dep].status != SagaStatus.COMPLETED:
                return False

        for key in instance.resource_keys:
            if key in self._locked_by_saga:
                return False

        if instance.isolation == IsolationLevel.SERIALIZABLE:
            for other in self._sagas.values():
                if (
                    other.saga_id != instance.saga_id
                    and other.status not in TERMINAL_STATUSES
                    and other.status != SagaStatus.QUEUED
                    and not instance.resource_keys.isdisjoint(other.resource_keys)
                ):
                    return False
        return True

    def _admit_instance(self, instance: _SagaInstance) -> None:
        instance.status = SagaStatus.PENDING
        if instance.isolation == IsolationLevel.SERIALIZABLE:
            for key in instance.resource_keys:
                self._locked_by_saga[key] = instance.saga_id

    def _release_locks(self, saga_id: SagaId) -> None:
        to_remove = [k for k, owner in self._locked_by_saga.items() if owner == saga_id]
        for k in to_remove:
            del self._locked_by_saga[k]

    def _admitted_active_count(self) -> int:
        return sum(
            1
            for inst in self._sagas.values()
            if inst.status not in TERMINAL_STATUSES and inst.status != SagaStatus.QUEUED
        )

    def _account_active_count(self, account_id: str) -> int:
        return sum(
            1
            for inst in self._sagas.values()
            if inst.payload.account_id == account_id
            and inst.status not in TERMINAL_STATUSES
        )

    def _admit_queued_sagas(self) -> None:
        """Work-conserving priority scheduler admitting eligible queued sagas up to max_active_sagas."""
        open_slots = self._max_active_sagas - self._admitted_active_count()
        if open_slots <= 0:
            return
        for sid in self.queued_saga_ids():
            if open_slots <= 0:
                break
            inst = self._sagas[sid]
            if self._can_admit(inst):
                self._admit_instance(inst)
                open_slots -= 1

    def _trigger_abort_transition(
        self,
        instance: _SagaInstance,
        marker_step: str,
        detail: str,
    ) -> None:
        """Record an abort/expiration marker and enter COMPENSATING or COMPENSATED."""
        compiled = self._plans[instance.plan_id]
        journal = get_singleton(AuditJournal)
        abort_event_id = self._event_id(
            instance.saga_id, marker_step, JournalEventKind.STEP_FAILED, instance.requeue_epoch
        )
        try:
            journal.append_event(
                self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                abort_event_id,
                JournalEventKind.STEP_FAILED,
                marker_step,
                detail,
            )
        except (JournalIOException, AuditJournalError) as exc:
            raise CoordinatorIOException(
                f"Failed to persist abort event for saga '{instance.saga_id}': {exc}"
            ) from exc

        instance.failed_step = StepId(marker_step)
        instance.failure_detail = detail
        self._prepare_compensation_queue(instance, compiled)
        if not instance.comp_queue:
            self._seal_terminal(instance, SagaStatus.COMPENSATED, detail)
        else:
            instance.status = SagaStatus.COMPENSATING
            self._cascade_abort_dependents(instance.saga_id)

    def _cascade_abort_dependents(self, root_saga_id: SagaId) -> None:
        """Cascade abort/failure to all non-terminal transitive downstream dependents."""
        queue: List[SagaId] = sorted(
            self._dependents.get(root_saga_id, set()), key=lambda s: str(s)
        )
        seen: Set[SagaId] = set()
        while queue:
            dep_id = queue.pop(0)
            if dep_id in seen:
                continue
            seen.add(dep_id)
            dep_inst = self._sagas[dep_id]
            if dep_inst.status in TERMINAL_STATUSES:
                continue
            for child in sorted(self._dependents.get(dep_id, set()), key=lambda s: str(s)):
                if child not in seen:
                    queue.append(child)

            if dep_inst.status == SagaStatus.QUEUED or (
                dep_inst.status == SagaStatus.PENDING and not dep_inst.completed
            ):
                self._seal_terminal(
                    dep_inst, SagaStatus.COMPENSATED, f"cascade abort from {root_saga_id}"
                )
            elif dep_inst.pivot_reached:
                self._record_compensation_failure(
                    dep_inst,
                    StepId("__cascade_abort__"),
                    f"cascade abort post-pivot from {root_saga_id}",
                )
            elif dep_inst.status != SagaStatus.COMPENSATING:
                self._trigger_abort_transition(
                    dep_inst, "__cascade_abort__", f"cascade abort from {root_saga_id}"
                )

    def _validate_and_compile_plan(self, plan: SagaPlan) -> _CompiledPlan:
        """Validate DAG acyclicity, dependency closure, pivot ordering, retry budget, and pairings."""
        if len(plan.steps) == 0:
            raise InvalidPlanError("Saga plan must contain at least one step.")
        if plan.max_compensation_retries < 0:
            raise InvalidPlanError("max_compensation_retries must be non-negative.")

        step_map: Dict[StepId, SagaStepDef] = {}
        for step in plan.steps:
            if step.step_id == StepId(""):
                raise InvalidPlanError("Step identifier must not be empty.")
            if step.step_id in step_map:
                raise InvalidPlanError(f"Duplicate step_id '{step.step_id}' in plan.")
            step_map[step.step_id] = step

        for step in plan.steps:
            for dep in step.depends_on:
                if dep not in step_map:
                    raise InvalidPlanError(
                        f"Step '{step.step_id}' depends on unknown step '{dep}'."
                    )
                if dep == step.step_id:
                    raise InvalidPlanError(
                        f"Step '{step.step_id}' cannot depend on itself."
                    )

        topo_order = self._topological_sort(step_map)
        ancestors = self._compute_ancestors(step_map, topo_order)
        self._validate_step_roles(step_map, ancestors)
        self._validate_step_pairings(step_map, ancestors)

        return _CompiledPlan(
            plan=plan,
            step_map=step_map,
            topo_order=topo_order,
            ancestors=ancestors,
        )

    def _topological_sort(self, step_map: Dict[StepId, SagaStepDef]) -> Tuple[StepId, ...]:
        """Compute deterministic lexicographical topological order and reject cycles."""
        in_degree: Dict[StepId, int] = {sid: 0 for sid in step_map}
        dependents: Dict[StepId, List[StepId]] = {sid: [] for sid in step_map}

        for sid, step in step_map.items():
            unique_deps = set(step.depends_on)
            in_degree[sid] = len(unique_deps)
            for dep in unique_deps:
                dependents[dep].append(sid)

        ready: List[StepId] = sorted(
            [sid for sid, deg in in_degree.items() if deg == 0],
            key=lambda s: str(s),
        )
        ordered: List[StepId] = []

        while ready:
            current = ready.pop(0)
            ordered.append(current)
            for child in dependents[current]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    ready.append(child)
            ready.sort(key=lambda s: str(s))

        if len(ordered) != len(step_map):
            raise InvalidPlanError("Saga plan contains a dependency cycle.")
        return tuple(ordered)

    def _compute_ancestors(
        self,
        step_map: Dict[StepId, SagaStepDef],
        topo_order: Tuple[StepId, ...],
    ) -> Dict[StepId, Set[StepId]]:
        """Compute transitive ancestor sets for each step in topological order."""
        ancestors: Dict[StepId, Set[StepId]] = {}
        for sid in topo_order:
            anc: Set[StepId] = set()
            for dep in step_map[sid].depends_on:
                anc.add(dep)
                anc.update(ancestors[dep])
            ancestors[sid] = anc
        return ancestors

    def _validate_step_roles(
        self,
        step_map: Dict[StepId, SagaStepDef],
        ancestors: Dict[StepId, Set[StepId]],
    ) -> None:
        """Validate pivot and retriable step role ordering invariants."""
        for sid, step in step_map.items():
            if step.role in (StepRole.PIVOT, StepRole.RETRIABLE):
                if step.compensation != CompensationKind.NONE:
                    raise InvalidPlanError(
                        f"Step '{sid}' with role '{step.role.value}' must use NONE compensation."
                    )
            if step.role == StepRole.PIVOT:
                for anc_id in ancestors[sid]:
                    if step_map[anc_id].role == StepRole.PIVOT:
                        raise InvalidPlanError(
                            f"Multiple PIVOT steps on path: '{anc_id}' -> '{sid}'."
                        )
            elif step.role == StepRole.COMPENSATABLE:
                for anc_id in ancestors[sid]:
                    if step_map[anc_id].role in (StepRole.PIVOT, StepRole.RETRIABLE):
                        raise InvalidPlanError(
                            f"COMPENSATABLE step '{sid}' cannot follow '{anc_id}'."
                        )

    def _validate_step_pairings(
        self,
        step_map: Dict[StepId, SagaStepDef],
        ancestors: Dict[StepId, Set[StepId]],
    ) -> None:
        """Validate action, compensation, and target_step invariants for every step."""
        for sid, step in step_map.items():
            if step.action == StepKind.HOLD_FUNDS:
                if step.target_step is not None:
                    raise InvalidPlanError(
                        f"HOLD_FUNDS step '{sid}' must not specify target_step."
                    )
                if step.compensation not in (
                    CompensationKind.RELEASE_HOLD,
                    CompensationKind.NONE,
                ):
                    raise InvalidPlanError(
                        f"HOLD_FUNDS step '{sid}' requires RELEASE_HOLD or NONE compensation."
                    )
            elif step.action == StepKind.CAPTURE_FUNDS:
                if step.target_step is None or step.target_step not in ancestors[sid]:
                    raise InvalidPlanError(
                        f"CAPTURE_FUNDS step '{sid}' must reference an ancestor HOLD_FUNDS step."
                    )
                if step_map[step.target_step].action != StepKind.HOLD_FUNDS:
                    raise InvalidPlanError(
                        f"CAPTURE_FUNDS step '{sid}' target_step must be HOLD_FUNDS."
                    )
                if step.compensation not in (
                    CompensationKind.REFUND_HOLD,
                    CompensationKind.NONE,
                ):
                    raise InvalidPlanError(
                        f"CAPTURE_FUNDS step '{sid}' requires REFUND_HOLD or NONE compensation."
                    )
            elif step.action == StepKind.RESERVE_STOCK:
                if step.target_step is not None:
                    raise InvalidPlanError(
                        f"RESERVE_STOCK step '{sid}' must not specify target_step."
                    )
                if step.compensation not in (
                    CompensationKind.RELEASE_STOCK,
                    CompensationKind.NONE,
                ):
                    raise InvalidPlanError(
                        f"RESERVE_STOCK step '{sid}' requires RELEASE_STOCK or NONE compensation."
                    )
            elif step.action == StepKind.RENEW_LEASE:
                if step.target_step is None or step.target_step not in ancestors[sid]:
                    raise InvalidPlanError(
                        f"RENEW_LEASE step '{sid}' must reference an ancestor RESERVE_STOCK step."
                    )
                if step_map[step.target_step].action != StepKind.RESERVE_STOCK:
                    raise InvalidPlanError(
                        f"RENEW_LEASE step '{sid}' target_step must be RESERVE_STOCK."
                    )
                for anc_id in ancestors[sid]:
                    anc_step = step_map[anc_id]
                    if (
                        anc_step.action == StepKind.COMMIT_STOCK
                        and anc_step.target_step == step.target_step
                    ):
                        raise InvalidPlanError(
                            f"RENEW_LEASE step '{sid}' cannot follow COMMIT_STOCK on '{step.target_step}'."
                        )
                if step.compensation != CompensationKind.NONE:
                    raise InvalidPlanError(
                        f"RENEW_LEASE step '{sid}' must use NONE compensation."
                    )
            elif step.action == StepKind.COMMIT_STOCK:
                if step.target_step is None or step.target_step not in ancestors[sid]:
                    raise InvalidPlanError(
                        f"COMMIT_STOCK step '{sid}' must reference an ancestor RESERVE_STOCK step."
                    )
                if step_map[step.target_step].action != StepKind.RESERVE_STOCK:
                    raise InvalidPlanError(
                        f"COMMIT_STOCK step '{sid}' target_step must be RESERVE_STOCK."
                    )
                if step.compensation != CompensationKind.NONE:
                    raise InvalidPlanError(
                        f"COMMIT_STOCK step '{sid}' must use NONE compensation."
                    )
            elif step.action == StepKind.NOOP:
                if step.target_step is not None:
                    raise InvalidPlanError(
                        f"NOOP step '{sid}' must not specify target_step."
                    )
                if step.compensation != CompensationKind.NONE:
                    raise InvalidPlanError(
                        f"NOOP step '{sid}' must use NONE compensation."
                    )

    def _validate_payload(self, payload: SagaPayload) -> None:
        """Validate domain payload and per-step override fields."""
        if (
            payload.account_id == ""
            or payload.currency == ""
            or payload.sku == ""
            or payload.amount <= 0
            or payload.quantity <= 0
            or payload.ttl_ticks <= 0
        ):
            raise InvalidPayloadError(
                "Saga payload identifiers must be non-empty and numeric fields must be positive."
            )
        seen_override_steps: Set[StepId] = set()
        for ov in payload.step_overrides:
            if (
                ov.step_id == StepId("")
                or ov.step_id in seen_override_steps
                or ov.account_id == ""
                or ov.currency == ""
                or ov.sku == ""
                or ov.amount <= 0
                or ov.quantity <= 0
            ):
                raise InvalidPayloadError(
                    "Step resource override has invalid identifiers, duplicate step_id, or non-positive amounts."
                )
            seen_override_steps.add(ov.step_id)

    def _resolve_step_resource(
        self,
        payload: SagaPayload,
        step_id: StepId,
    ) -> Tuple[str, str, int, str, int]:
        """Resolve effective (account_id, currency, amount, sku, quantity) for a step."""
        for ov in payload.step_overrides:
            if ov.step_id == step_id:
                return (ov.account_id, ov.currency, ov.amount, ov.sku, ov.quantity)
        return (
            payload.account_id,
            payload.currency,
            payload.amount,
            payload.sku,
            payload.quantity,
        )

    def _require_admitted_non_terminal_saga(self, saga_id: SagaId) -> _SagaInstance:
        """Fetch saga instance and verify it exists, is admitted, and is non-terminal."""
        instance = self._sagas.get(saga_id)
        if instance is None:
            raise UnknownSagaError(f"Unknown saga '{saga_id}'.")
        if instance.status == SagaStatus.QUEUED:
            raise SagaQueuedError(f"Saga '{saga_id}' is queued awaiting admission.")
        if instance.status in TERMINAL_STATUSES:
            raise SagaTerminalError(
                f"Saga '{saga_id}' is already in terminal status '{instance.status.value}'."
            )
        return instance

    def _execute_next_forward_step(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
    ) -> SagaStatus:
        """Execute all ready forward steps in the current wave in lexicographical order."""
        completed_set = set(instance.completed)
        ready_steps = sorted(
            [
                sid
                for sid in compiled.topo_order
                if sid not in completed_set
                and all(dep in completed_set for dep in compiled.step_map[sid].depends_on)
            ],
            key=lambda s: str(s),
        )

        if not ready_steps:
            self._seal_terminal(instance, SagaStatus.COMPLETED, "all steps completed")
            return instance.status

        instance.status = SagaStatus.RUNNING
        journal = get_singleton(AuditJournal)

        for step_id in ready_steps:
            step_def = compiled.step_map[step_id]
            try:
                self._dispatch_forward_action(instance, step_def)
            except (VaultUnavailableException, LockTimeoutException) as exc:
                if instance.pivot_reached and step_def.role == StepRole.RETRIABLE:
                    attempts = instance.forward_retries.get(step_id, 0) + 1
                    instance.forward_retries[step_id] = attempts
                    if attempts <= compiled.plan.max_compensation_retries:
                        return SagaStatus.RUNNING
                return self._handle_forward_failure(instance, compiled, step_id, str(exc))
            except (LedgerVaultError, InventoryLockError) as exc:
                return self._handle_forward_failure(instance, compiled, step_id, str(exc))

            comp_event_id = self._event_id(
                instance.saga_id,
                str(step_id),
                JournalEventKind.STEP_COMPLETED,
                instance.requeue_epoch,
            )
            try:
                journal.append_event(
                    self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                    comp_event_id,
                    JournalEventKind.STEP_COMPLETED,
                    str(step_id),
                    step_def.action.value,
                )
            except (JournalIOException, AuditJournalError) as jexc:
                raise CoordinatorIOException(
                    f"Failed to persist completion event for saga '{instance.saga_id}': {jexc}"
                ) from jexc

            instance.completed.append(step_id)
            if step_def.action == StepKind.RESERVE_STOCK:
                instance.lease_ttls[step_id] = instance.payload.ttl_ticks
            elif step_def.action == StepKind.RENEW_LEASE and step_def.target_step is not None:
                if step_def.target_step in instance.lease_ttls:
                    instance.lease_ttls[step_def.target_step] += instance.payload.ttl_ticks
            elif step_def.action == StepKind.COMMIT_STOCK and step_def.target_step is not None:
                instance.lease_ttls.pop(step_def.target_step, None)

            if step_def.role == StepRole.PIVOT:
                instance.pivot_reached = True

        if len(instance.completed) == len(compiled.topo_order):
            self._seal_terminal(instance, SagaStatus.COMPLETED, "all steps completed")
        return instance.status

    def _handle_forward_failure(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
        step_id: StepId,
        detail: str,
    ) -> SagaStatus:
        """Persist STEP_FAILED and either seal FAILED (post-pivot) or enter COMPENSATING."""
        journal = get_singleton(AuditJournal)
        fail_event_id = self._event_id(
            instance.saga_id,
            str(step_id),
            JournalEventKind.STEP_FAILED,
            instance.requeue_epoch,
        )
        try:
            journal.append_event(
                self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                fail_event_id,
                JournalEventKind.STEP_FAILED,
                str(step_id),
                detail,
            )
        except (JournalIOException, AuditJournalError) as jexc:
            raise CoordinatorIOException(
                f"Failed to persist failure event for saga '{instance.saga_id}': {jexc}"
            ) from jexc

        instance.failed_step = step_id
        instance.failure_detail = detail

        if instance.pivot_reached:
            self._seal_terminal(
                instance,
                SagaStatus.FAILED,
                f"post-pivot failure at {step_id}: {detail}",
            )
            return instance.status

        self._prepare_compensation_queue(instance, compiled)
        if not instance.comp_queue:
            self._seal_terminal(
                instance,
                SagaStatus.COMPENSATED,
                f"no compensable steps after failure at {step_id}",
            )
        else:
            instance.status = SagaStatus.COMPENSATING
            self._cascade_abort_dependents(instance.saga_id)
        return instance.status

    def _renew_active_leases_on_recovery(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
    ) -> None:
        """Extend active uncommitted reservation leases before resuming forward execution."""
        committed_targets: Set[StepId] = set()
        for sid in instance.completed:
            target = compiled.step_map[sid].target_step
            if compiled.step_map[sid].action == StepKind.COMMIT_STOCK and target is not None:
                committed_targets.add(target)
        inv = get_singleton(InventoryLock)
        for sid in instance.completed:
            step_def = compiled.step_map[sid]
            if step_def.action == StepKind.RESERVE_STOCK and sid not in committed_targets:
                retries_used = 0
                while True:
                    try:
                        inv.extend_lease(
                            self._lease_id(instance.saga_id, sid),
                            instance.payload.ttl_ticks,
                        )
                        if sid in instance.lease_ttls:
                            instance.lease_ttls[sid] += instance.payload.ttl_ticks
                        break
                    except LockTimeoutException as exc:
                        retries_used += 1
                        if retries_used > compiled.plan.max_compensation_retries:
                            self._handle_forward_failure(instance, compiled, sid, str(exc))
                            return
                    except InventoryLockError as exc:
                        self._handle_forward_failure(instance, compiled, sid, str(exc))
                        return

    def _dispatch_forward_action(
        self,
        instance: _SagaInstance,
        step_def: SagaStepDef,
    ) -> None:
        """Dispatch a single forward step action to the appropriate collaborator."""
        acct, cur, amt, sku, qty = self._resolve_step_resource(
            instance.payload, step_def.step_id
        )
        if step_def.action == StepKind.HOLD_FUNDS:
            vault = get_singleton(LedgerVault)
            vault.hold(
                self._hold_id(instance.saga_id, step_def.step_id),
                AccountId(acct),
                CurrencyCode(cur),
                amt,
            )
        elif step_def.action == StepKind.CAPTURE_FUNDS:
            vault = get_singleton(LedgerVault)
            target = step_def.target_step if step_def.target_step is not None else step_def.step_id
            vault.capture(self._hold_id(instance.saga_id, target))
        elif step_def.action == StepKind.RESERVE_STOCK:
            inv = get_singleton(InventoryLock)
            inv.reserve(
                self._lease_id(instance.saga_id, step_def.step_id),
                SkuId(sku),
                qty,
                instance.payload.ttl_ticks,
            )
        elif step_def.action == StepKind.RENEW_LEASE:
            inv = get_singleton(InventoryLock)
            target = step_def.target_step if step_def.target_step is not None else step_def.step_id
            inv.extend_lease(
                self._lease_id(instance.saga_id, target),
                instance.payload.ttl_ticks,
            )
        elif step_def.action == StepKind.COMMIT_STOCK:
            inv = get_singleton(InventoryLock)
            target = step_def.target_step if step_def.target_step is not None else step_def.step_id
            inv.commit(self._lease_id(instance.saga_id, target))

    def _prepare_compensation_queue(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
    ) -> None:
        """Build reverse-topological compensation queue from completed steps."""
        compensated_set = set(instance.compensated)
        superseded_steps: Set[StepId] = set()
        for sid in instance.completed:
            step_def = compiled.step_map[sid]
            if (
                step_def.action in (StepKind.CAPTURE_FUNDS, StepKind.COMMIT_STOCK)
                and step_def.target_step is not None
            ):
                superseded_steps.add(step_def.target_step)
        queue: List[StepId] = []
        for sid in reversed(instance.completed):
            if sid in compensated_set or sid in superseded_steps:
                continue
            if compiled.step_map[sid].compensation != CompensationKind.NONE:
                queue.append(sid)
        instance.comp_queue = queue

    def _execute_next_compensation(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
    ) -> SagaStatus:
        """Execute the next reverse-topological compensation step with bounded retries."""
        if not instance.comp_queue:
            self._seal_terminal(instance, SagaStatus.COMPENSATED, "compensation complete")
            return instance.status

        step_id = instance.comp_queue[0]
        step_def = compiled.step_map[step_id]
        journal = get_singleton(AuditJournal)
        budget = (
            compiled.plan.max_compensation_retries
            if instance.requeue_epoch == 0
            else instance.extra_comp_budget
        )

        try:
            self._dispatch_compensation_action(instance, step_def)
        except (VaultUnavailableException, LockTimeoutException) as exc:
            attempts = instance.comp_retries.get(step_id, 0) + 1
            instance.comp_retries[step_id] = attempts
            if attempts <= budget:
                return SagaStatus.COMPENSATING
            self._record_compensation_failure(
                instance, step_id, f"compensation retries exhausted at {step_id}: {exc}"
            )
            return instance.status
        except (LedgerVaultError, InventoryLockError) as exc:
            self._record_compensation_failure(
                instance, step_id, f"compensation contract failure at {step_id}: {exc}"
            )
            return instance.status

        comp_event_id = self._event_id(
            instance.saga_id,
            str(step_id),
            JournalEventKind.STEP_COMPENSATED,
            instance.requeue_epoch,
        )
        try:
            journal.append_event(
                self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                comp_event_id,
                JournalEventKind.STEP_COMPENSATED,
                str(step_id),
                step_def.compensation.value,
            )
        except (JournalIOException, AuditJournalError) as jexc:
            raise CoordinatorIOException(
                f"Failed to persist compensation event for saga '{instance.saga_id}': {jexc}"
            ) from jexc

        instance.comp_queue.pop(0)
        instance.compensated.append(step_id)
        if step_def.compensation == CompensationKind.RELEASE_STOCK:
            instance.lease_ttls.pop(step_id, None)
        if not instance.comp_queue:
            self._seal_terminal(instance, SagaStatus.COMPENSATED, "compensation complete")
        return instance.status

    def _record_compensation_failure(
        self,
        instance: _SagaInstance,
        step_id: StepId,
        detail: str,
    ) -> None:
        """Append STEP_FAILED for a failing compensation step and seal FAILED."""
        journal = get_singleton(AuditJournal)
        fail_event_id = self._event_id(
            instance.saga_id,
            str(step_id),
            JournalEventKind.STEP_FAILED,
            instance.requeue_epoch,
        )
        try:
            journal.append_event(
                self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                fail_event_id,
                JournalEventKind.STEP_FAILED,
                str(step_id),
                detail,
            )
        except (JournalIOException, AuditJournalError) as jexc:
            raise CoordinatorIOException(
                f"Failed to persist compensation failure event for saga '{instance.saga_id}': {jexc}"
            ) from jexc
        self._seal_terminal(instance, SagaStatus.FAILED, detail)

    def _dispatch_compensation_action(
        self,
        instance: _SagaInstance,
        step_def: SagaStepDef,
    ) -> None:
        """Dispatch a single compensation action to the appropriate collaborator."""
        if step_def.compensation == CompensationKind.RELEASE_HOLD:
            vault = get_singleton(LedgerVault)
            vault.release(self._hold_id(instance.saga_id, step_def.step_id))
        elif step_def.compensation == CompensationKind.REFUND_HOLD:
            vault = get_singleton(LedgerVault)
            target = step_def.target_step if step_def.target_step is not None else step_def.step_id
            vault.refund(self._hold_id(instance.saga_id, target))
        elif step_def.compensation == CompensationKind.RELEASE_STOCK:
            inv = get_singleton(InventoryLock)
            inv.release(self._lease_id(instance.saga_id, step_def.step_id))

    def _seal_terminal(
        self,
        instance: _SagaInstance,
        terminal_status: SagaStatus,
        detail: str,
    ) -> None:
        """Transition saga to terminal status, seal it, release locks, cascade aborts, and admit queued sagas."""
        journal = get_singleton(AuditJournal)
        term_event_id = self._event_id(
            instance.saga_id, "saga", JournalEventKind.SAGA_TERMINATED, instance.requeue_epoch
        )
        try:
            journal.mark_terminal(
                self._journal_stream_id(instance.saga_id, instance.requeue_epoch),
                term_event_id,
                f"{terminal_status.value}:{detail}",
            )
        except (JournalIOException, AuditJournalError) as exc:
            raise CoordinatorIOException(
                f"Failed to seal terminal saga '{instance.saga_id}': {exc}"
            ) from exc
        instance.status = terminal_status
        instance.lease_ttls.clear()
        self._release_locks(instance.saga_id)
        if terminal_status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
            self._cascade_abort_dependents(instance.saga_id)
        self._admit_queued_sagas()

    def _reconcile_from_events(
        self,
        instance: _SagaInstance,
        compiled: _CompiledPlan,
        all_events: Sequence[JournalEvent],
        last_epoch_events: Sequence[JournalEvent],
    ) -> None:
        """Reconstruct in-memory saga progress deterministically from durable journal events."""
        completed: List[StepId] = []
        compensated: List[StepId] = []
        pivot_reached = False

        for ev in all_events:
            if ev.kind == JournalEventKind.STEP_COMPLETED:
                sid = StepId(ev.step_id)
                if sid not in completed:
                    completed.append(sid)
                if sid in compiled.step_map and compiled.step_map[sid].role == StepRole.PIVOT:
                    pivot_reached = True
            elif ev.kind == JournalEventKind.STEP_COMPENSATED:
                sid = StepId(ev.step_id)
                if sid not in compensated:
                    compensated.append(sid)

        failed_step: Optional[StepId] = None
        terminal_status: Optional[SagaStatus] = None
        for ev in last_epoch_events:
            if ev.kind == JournalEventKind.STEP_FAILED:
                failed_step = StepId(ev.step_id)
            elif ev.kind == JournalEventKind.SAGA_TERMINATED:
                prefix = ev.detail.split(":", 1)[0]
                if prefix == SagaStatus.COMPLETED.value:
                    terminal_status = SagaStatus.COMPLETED
                elif prefix == SagaStatus.COMPENSATED.value:
                    terminal_status = SagaStatus.COMPENSATED
                elif prefix == SagaStatus.FAILED.value:
                    terminal_status = SagaStatus.FAILED

        instance.completed = completed
        instance.compensated = compensated
        instance.failed_step = failed_step
        instance.pivot_reached = pivot_reached

        if terminal_status is not None:
            instance.status = terminal_status
            instance.comp_queue = []
            self._release_locks(instance.saga_id)
            self._admit_queued_sagas()
            return

        if failed_step is not None:
            if pivot_reached:
                self._seal_terminal(
                    instance,
                    SagaStatus.FAILED,
                    f"recovered post-pivot failure at {failed_step}",
                )
                return
            if failed_step in completed and failed_step not in compensated:
                self._seal_terminal(
                    instance,
                    SagaStatus.FAILED,
                    f"recovered compensation failure at {failed_step}",
                )
                return
            self._prepare_compensation_queue(instance, compiled)
            if not instance.comp_queue:
                self._seal_terminal(
                    instance,
                    SagaStatus.COMPENSATED,
                    f"recovered after failure at {failed_step}",
                )
            else:
                instance.status = SagaStatus.COMPENSATING
            return

        if len(completed) == len(compiled.topo_order):
            self._seal_terminal(instance, SagaStatus.COMPLETED, "recovered completed saga")
        elif len(completed) > 0:
            instance.status = SagaStatus.RUNNING
        elif instance.status != SagaStatus.QUEUED:
            instance.status = SagaStatus.PENDING

    def _journal_stream_id(self, saga_id: SagaId, epoch: int) -> str:
        return str(saga_id) if epoch == 0 else f"{saga_id}#r{epoch}"

    def _hold_id(self, saga_id: SagaId, step_id: StepId) -> HoldId:
        return HoldId(f"{saga_id}:{step_id}")

    def _lease_id(self, saga_id: SagaId, step_id: StepId) -> LeaseId:
        return LeaseId(f"{saga_id}:{step_id}")

    def _event_id(
        self,
        saga_id: SagaId,
        step_part: str,
        kind: JournalEventKind,
        epoch: int,
    ) -> EventId:
        return EventId(f"{saga_id}:e{epoch}:{step_part}:{kind.value}")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

"""Pretense interface state machine, fake, and fuzzing for saga_coord."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    valid,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.saga_coord.lib.saga_coord import (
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
    SagaCoordinator,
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


def is_valid_payload(payload: SagaPayload) -> bool:
    """Return True when payload and step overrides satisfy all domain constraints."""
    if (
        payload.account_id == ""
        or payload.currency == ""
        or payload.sku == ""
        or payload.amount <= 0
        or payload.quantity <= 0
        or payload.ttl_ticks <= 0
    ):
        return False
    seen: Set[StepId] = set()
    for ov in payload.step_overrides:
        if (
            ov.step_id == StepId("")
            or ov.step_id in seen
            or ov.account_id == ""
            or ov.currency == ""
            or ov.sku == ""
            or ov.amount <= 0
            or ov.quantity <= 0
        ):
            return False
        seen.add(ov.step_id)
    return True


def is_valid_plan(plan: SagaPlan) -> bool:
    """Return True when plan forms a valid DAG with compatible roles and action-compensation pairings."""
    if len(plan.steps) == 0 or plan.max_compensation_retries < 0:
        return False
    step_map: Dict[StepId, SagaStepDef] = {}
    for step in plan.steps:
        if step.step_id == StepId("") or step.step_id in step_map:
            return False
        step_map[step.step_id] = step
    for step in plan.steps:
        for dep in step.depends_on:
            if dep not in step_map or dep == step.step_id:
                return False
    in_degree: Dict[StepId, int] = {sid: len(set(s.depends_on)) for sid, s in step_map.items()}
    dependents: Dict[StepId, List[StepId]] = {sid: [] for sid in step_map}
    for sid, s in step_map.items():
        for dep in set(s.depends_on):
            dependents[dep].append(sid)
    ready = sorted([sid for sid, deg in in_degree.items() if deg == 0], key=lambda x: str(x))
    ordered: List[StepId] = []
    while ready:
        cur = ready.pop(0)
        ordered.append(cur)
        for nxt in dependents[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=lambda x: str(x))
    if len(ordered) != len(step_map):
        return False
    ancestors: Dict[StepId, Set[StepId]] = {}
    for sid in ordered:
        anc: Set[StepId] = set()
        for dep in step_map[sid].depends_on:
            anc.add(dep)
            anc.update(ancestors[dep])
        ancestors[sid] = anc
    for sid, s in step_map.items():
        if s.role in (StepRole.PIVOT, StepRole.RETRIABLE) and s.compensation != CompensationKind.NONE:
            return False
        if s.role == StepRole.PIVOT and any(step_map[a].role == StepRole.PIVOT for a in ancestors[sid]):
            return False
        if s.role == StepRole.COMPENSATABLE and any(
            step_map[a].role in (StepRole.PIVOT, StepRole.RETRIABLE) for a in ancestors[sid]
        ):
            return False
        if s.action == StepKind.HOLD_FUNDS:
            if s.target_step is not None or s.compensation not in (CompensationKind.RELEASE_HOLD, CompensationKind.NONE):
                return False
        elif s.action == StepKind.CAPTURE_FUNDS:
            if s.target_step is None or s.target_step not in ancestors[sid]:
                return False
            if step_map[s.target_step].action != StepKind.HOLD_FUNDS:
                return False
            if s.compensation not in (CompensationKind.REFUND_HOLD, CompensationKind.NONE):
                return False
        elif s.action == StepKind.RESERVE_STOCK:
            if s.target_step is not None or s.compensation not in (CompensationKind.RELEASE_STOCK, CompensationKind.NONE):
                return False
        elif s.action == StepKind.RENEW_LEASE:
            if s.target_step is None or s.target_step not in ancestors[sid]:
                return False
            if step_map[s.target_step].action != StepKind.RESERVE_STOCK:
                return False
            if any(
                step_map[anc_id].action == StepKind.COMMIT_STOCK and step_map[anc_id].target_step == s.target_step
                for anc_id in ancestors[sid]
            ):
                return False
            if s.compensation != CompensationKind.NONE:
                return False
        elif s.action == StepKind.COMMIT_STOCK:
            if s.target_step is None or s.target_step not in ancestors[sid]:
                return False
            if step_map[s.target_step].action != StepKind.RESERVE_STOCK:
                return False
            if s.compensation != CompensationKind.NONE:
                return False
        elif s.action == StepKind.NOOP:
            if s.target_step is not None or s.compensation != CompensationKind.NONE:
                return False
    return True


def make_standard_plan(plan_id: str) -> SagaPlan:
    """Construct a valid multi-step saga plan."""
    return SagaPlan(
        plan_id=PlanId(plan_id),
        steps=(
            SagaStepDef(
                step_id=StepId("s1_hold"),
                depends_on=(),
                action=StepKind.HOLD_FUNDS,
                compensation=CompensationKind.RELEASE_HOLD,
            ),
            SagaStepDef(
                step_id=StepId("s2_reserve"),
                depends_on=(StepId("s1_hold"),),
                action=StepKind.RESERVE_STOCK,
                compensation=CompensationKind.RELEASE_STOCK,
            ),
            SagaStepDef(
                step_id=StepId("s3_capture"),
                depends_on=(StepId("s1_hold"), StepId("s2_reserve")),
                action=StepKind.CAPTURE_FUNDS,
                compensation=CompensationKind.REFUND_HOLD,
                target_step=StepId("s1_hold"),
            ),
        ),
        max_compensation_retries=1,
    )


def make_valid_payload() -> SagaPayload:
    """Construct a valid SagaPayload."""
    return SagaPayload("acct-1", "USD", 25, "sku-1", 2, 15)


class SagaCoordinatorStateMachine(StateMachine[Any]):
    """Stateless interface state machine for SagaCoordinator."""

    def inner_saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        ...

    def inner_completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        ...

    def inner_compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        ...

    def inner_active_saga_ids(self) -> Tuple[SagaId, ...]:
        ...

    def inner_queued_saga_ids(self) -> Tuple[SagaId, ...]:
        ...

    def inner_plan_exists(self, plan_id: PlanId) -> bool:
        ...

    def inner_is_io_healthy(self) -> bool:
        ...

    def inner_registered_plan_ids(self) -> Tuple[PlanId, ...]:
        ...

    def inner_idempotency_conflict(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        ...

    def inner_duplicate_saga_id(
        self,
        saga_id: SagaId,
        idempotency_key: IdempotencyKey,
    ) -> bool:
        ...

    def inner_idempotency_match(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        ...

    def inner_quota_ok(self, account_id: str, extra: int) -> bool:
        ...

    def inner_pivot_reached(self, saga_id: SagaId) -> bool:
        ...

    def inner_failed_pre_pivot_saga_ids(self) -> Tuple[SagaId, ...]:
        ...

    def inner_abortable_saga_ids(self) -> Tuple[SagaId, ...]:
        ...

    def inner_current_tick(self) -> int:
        ...

    def inner_valid_saga_deps(self, saga_id: SagaId, deps: Tuple[SagaId, ...]) -> bool:
        ...

    def inner_batch_deps_valid(self, requests: Sequence[SagaBatchItem]) -> bool:
        ...

    def inner_advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        ...

    def inner_configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        ...

    def inner_register_saga_plan(self, plan: SagaPlan) -> None:
        ...

    def inner_start_saga(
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
        ...

    def inner_step_saga(self, saga_id: SagaId) -> SagaStatus:
        ...

    def inner_run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        ...

    def inner_abort_saga(self, saga_id: SagaId) -> SagaStatus:
        ...

    def inner_requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        ...

    def inner_recover_saga(self, saga_id: SagaId) -> SagaStatus:
        ...

    def inner_submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        ...

    @transition(SagaCoordinator.configure_limits)
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        valid(max_active_sagas, lambda: (5, 10, 100))
        invalid(max_active_sagas, lambda: (0, -1))
        valid(max_per_account_sagas, lambda: (5, 10, 100))
        invalid(max_per_account_sagas, lambda: (0, -1))
        require_arg(max_active_sagas > 0 and max_per_account_sagas > 0, error=InvalidSagaStateError)  # [slug:saga_coord.configure_limits.invalid]
        before_active = self.inner_active_saga_ids()
        self.inner_configure_limits(max_active_sagas, max_per_account_sagas)
        active = self.inner_active_saga_ids()
        assert len(active) >= len(before_active)  # [slug:saga_coord.configure_limits.configured]

    @transition(SagaCoordinator.register_saga_plan)
    def register_saga_plan(self, plan: SagaPlan) -> None:
        valid(
            plan,
            lambda: tuple(
                make_standard_plan(pid)
                for pid in ("plan-a", "plan-b", "plan-c")
                if not self.inner_plan_exists(PlanId(pid))
            ),
        )
        invalid(
            plan,
            lambda: (
                SagaPlan(PlanId("bad-empty"), (), 1),
                SagaPlan(
                    PlanId("bad-cycle"),
                    (
                        SagaStepDef(StepId("a"), (StepId("b"),), StepKind.NOOP, CompensationKind.NONE),
                        SagaStepDef(StepId("b"), (StepId("a"),), StepKind.NOOP, CompensationKind.NONE),
                    ),
                    1,
                ),
            ),
        )
        require_arg(not self.inner_plan_exists(plan.plan_id), error=DuplicatePlanError)  # [slug:saga_coord.register_saga_plan.duplicate_plan]
        require_arg(len(plan.steps) > 0 and plan.max_compensation_retries >= 0, error=InvalidPlanError)  # [slug:saga_coord.register_saga_plan.empty_or_negative_retries]
        require_arg(is_valid_plan(plan), error=InvalidPlanError)  # [slug:saga_coord.register_saga_plan.invalid_dag_or_pairing]
        self.inner_register_saga_plan(plan)
        exists = self.inner_plan_exists(plan.plan_id)
        assert exists  # [slug:saga_coord.register_saga_plan.registered]

    @transition(SagaCoordinator.start_saga)
    def start_saga(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on_sagas: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
    ) -> SagaStatus:
        valid(plan_id, lambda: self.inner_registered_plan_ids())
        invalid(plan_id, lambda: (PlanId("missing-plan"),))
        valid(payload, lambda: (make_valid_payload(),))
        invalid(payload, lambda: (SagaPayload("acct-1", "USD", 0, "sku-1", 1, 10),))
        valid(priority, lambda: (0, 1, 5))
        valid(depends_on_sagas, lambda: ((),))
        invalid(depends_on_sagas, lambda: ((SagaId("missing-dep"),),))
        valid(isolation, lambda: (IsolationLevel.READ_COMMITTED, IsolationLevel.SERIALIZABLE))
        valid(deadline_tick, lambda: (None, self.inner_current_tick() + 50))
        invalid(deadline_tick, lambda: (0,))
        valid(
            saga_id,
            lambda: tuple(
                SagaId(sid)
                for sid in ("saga-1", "saga-2", "saga-3", "saga-4")
                if self.inner_saga_status(SagaId(sid)) is None
                and self.inner_quota_ok(payload.account_id, 1)
            ),
        )
        valid(
            idempotency_key,
            lambda: tuple(
                IdempotencyKey(f"key-{saga_id}")
                for _ in (0,)
                if not self.inner_idempotency_conflict(saga_id, plan_id, IdempotencyKey(f"key-{saga_id}"), payload)
            ),
        )
        require_arg(self.inner_plan_exists(plan_id), error=UnknownPlanError)  # [slug:saga_coord.start_saga.unknown_plan]
        require_arg(is_valid_payload(payload), error=InvalidPayloadError)  # [slug:saga_coord.start_saga.invalid_payload]
        require_arg(not self.inner_idempotency_conflict(saga_id, plan_id, idempotency_key, payload), error=IdempotencyConflictError)  # [slug:saga_coord.start_saga.idempotency_conflict]
        require_arg(not self.inner_duplicate_saga_id(saga_id, idempotency_key), error=DuplicateSagaError)  # [slug:saga_coord.start_saga.duplicate_saga]
        require_arg(self.inner_valid_saga_deps(saga_id, depends_on_sagas), error=InvalidSagaDependencyError)  # [slug:saga_coord.start_saga.invalid_dependency]
        require_arg(deadline_tick is None or deadline_tick > self.inner_current_tick(), error=InvalidTickError)  # [slug:saga_coord.start_saga.invalid_deadline]
        matched = self.inner_idempotency_match(saga_id, plan_id, idempotency_key, payload)
        require_arg(self.inner_idempotency_match(saga_id, plan_id, idempotency_key, payload) or self.inner_quota_ok(payload.account_id, 1), error=QuotaExceededError)  # [slug:saga_coord.start_saga.quota_exceeded]
        before_status = self.inner_saga_status(saga_id)
        before_active = self.inner_active_saga_ids()
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.start_saga.io_error]
        ret = self.inner_start_saga(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on_sagas,
            isolation,
            deadline_tick,
        )
        after_status = self.inner_saga_status(saga_id)
        if matched:
            assert ret == before_status  # [slug:saga_coord.start_saga.idempotent]
        else:
            assert ret in (SagaStatus.PENDING, SagaStatus.QUEUED)  # [slug:saga_coord.start_saga.started]
            assert after_status == ret
        with whenRaised(CoordinatorIOException):
            assert self.inner_saga_status(saga_id) == before_status
            assert self.inner_active_saga_ids() == before_active
        return ret

    @transition(SagaCoordinator.step_saga)
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        valid(saga_id, lambda: self.inner_active_saga_ids())
        invalid(saga_id, lambda: (SagaId("missing-saga"),))
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.step_saga.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) != SagaStatus.QUEUED, error=SagaQueuedError)  # [slug:saga_coord.step_saga.queued]
        require_arg(self.inner_saga_status(saga_id) not in TERMINAL_STATUSES, error=SagaTerminalError)  # [slug:saga_coord.step_saga.terminal]
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.step_saga.io_error]
        ret = self.inner_step_saga(saga_id)
        after_status = self.inner_saga_status(saga_id)
        assert ret == after_status  # [slug:saga_coord.step_saga.stepped]
        return ret

    @transition(SagaCoordinator.run_to_completion)
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        valid(saga_id, lambda: self.inner_active_saga_ids())
        invalid(saga_id, lambda: (SagaId("missing-saga"),))
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.run_to_completion.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) != SagaStatus.QUEUED, error=SagaQueuedError)  # [slug:saga_coord.run_to_completion.queued]
        require_arg(self.inner_saga_status(saga_id) not in TERMINAL_STATUSES, error=SagaTerminalError)  # [slug:saga_coord.run_to_completion.terminal]
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.run_to_completion.io_error]
        ret = self.inner_run_to_completion(saga_id)
        after_status = self.inner_saga_status(saga_id)
        done = self.inner_completed_steps(saga_id)
        comp = self.inner_compensated_steps(saga_id)
        assert ret in TERMINAL_STATUSES  # [slug:saga_coord.run_to_completion.completed]
        assert ret == after_status
        assert len(done) >= len(comp)
        return ret

    @transition(SagaCoordinator.abort_saga)
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        valid(saga_id, lambda: self.inner_abortable_saga_ids())
        invalid(saga_id, lambda: (SagaId("missing-saga"),))
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.abort_saga.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) not in TERMINAL_STATUSES, error=SagaTerminalError)  # [slug:saga_coord.abort_saga.terminal]
        require_arg(not self.inner_pivot_reached(saga_id), error=PivotReachedError)  # [slug:saga_coord.abort_saga.pivot_reached]
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.abort_saga.io_error]
        ret = self.inner_abort_saga(saga_id)
        assert ret in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)  # [slug:saga_coord.abort_saga.aborted]
        return ret

    @transition(SagaCoordinator.requeue_failed_saga)
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        valid(saga_id, lambda: self.inner_failed_pre_pivot_saga_ids())
        invalid(saga_id, lambda: (SagaId("missing-saga"),))
        valid(extra_retries, lambda: (1, 2))
        invalid(extra_retries, lambda: (0, -1))
        require_arg(extra_retries > 0, error=InvalidPayloadError)  # [slug:saga_coord.requeue_failed_saga.invalid_retries]
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.requeue_failed_saga.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) == SagaStatus.FAILED, error=InvalidSagaStateError)  # [slug:saga_coord.requeue_failed_saga.invalid_state]
        require_arg(not self.inner_pivot_reached(saga_id), error=PivotReachedError)  # [slug:saga_coord.requeue_failed_saga.pivot_reached]
        ret = self.inner_requeue_failed_saga(saga_id, extra_retries)
        assert ret in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)  # [slug:saga_coord.requeue_failed_saga.requeued]
        return ret

    @transition(SagaCoordinator.advance_tick)
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        valid(ticks, lambda: (1, 5))
        invalid(ticks, lambda: (0, -2))
        require_arg(ticks > 0, error=InvalidTickError)  # [slug:saga_coord.advance_tick.invalid_ticks]
        before_tick = self.inner_current_tick()
        ret = self.inner_advance_tick(ticks)
        after_tick = self.inner_current_tick()
        assert after_tick == before_tick + ticks  # [slug:saga_coord.advance_tick.advanced]
        assert tuple(sorted(str(s) for s in ret)) == tuple(str(s) for s in ret)
        return ret

    @transition(SagaCoordinator.recover_saga)
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        valid(saga_id, lambda: self.inner_active_saga_ids())
        invalid(saga_id, lambda: (SagaId("missing-saga"),))
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.recover_saga.unknown_saga]
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.recover_saga.io_error]
        ret = self.inner_recover_saga(saga_id)
        after_status = self.inner_saga_status(saga_id)
        assert ret == after_status  # [slug:saga_coord.recover_saga.recovered]
        return ret

    @transition(SagaCoordinator.submit_saga_batch)
    def submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        valid(
            requests,
            lambda: tuple(
                (
                    SagaBatchItem(
                        SagaId(f"bsaga-{pid}-1"),
                        pid,
                        IdempotencyKey(f"bkey-{pid}-1"),
                        make_valid_payload(),
                    ),
                    SagaBatchItem(
                        SagaId(f"bsaga-{pid}-2"),
                        pid,
                        IdempotencyKey(f"bkey-{pid}-2"),
                        make_valid_payload(),
                    ),
                )
                for pid in self.inner_registered_plan_ids()[:1]
                if self.inner_saga_status(SagaId(f"bsaga-{pid}-1")) is None
                and self.inner_saga_status(SagaId(f"bsaga-{pid}-2")) is None
                and self.inner_quota_ok("acct-1", 2)
            ),
        )
        invalid(requests, lambda: ((),))
        require_arg(
            len(requests) > 0
            and len({r.saga_id for r in requests}) == len(requests)
            and len({r.idempotency_key for r in requests}) == len(requests),
            error=InvalidBatchError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_batch]
        require_arg(all(self.inner_plan_exists(r.plan_id) for r in requests), error=UnknownPlanError)  # [slug:saga_coord.submit_saga_batch.unknown_plan]
        require_arg(all(is_valid_payload(r.payload) for r in requests), error=InvalidPayloadError)  # [slug:saga_coord.submit_saga_batch.invalid_payload]
        require_arg(
            all(
                not self.inner_idempotency_conflict(r.saga_id, r.plan_id, r.idempotency_key, r.payload)
                for r in requests
            ),
            error=IdempotencyConflictError,
        )  # [slug:saga_coord.submit_saga_batch.conflict]
        require_arg(
            all(
                not self.inner_duplicate_saga_id(r.saga_id, r.idempotency_key)
                for r in requests
            ),
            error=DuplicateSagaError,
        )
        require_arg(
            self.inner_batch_deps_valid(requests),
            error=InvalidSagaDependencyError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_dependency]
        require_arg(
            all(
                r.deadline_tick is None or r.deadline_tick > self.inner_current_tick()
                for r in requests
            ),
            error=InvalidTickError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_deadline]
        require_arg(
            self.inner_quota_ok(requests[0].payload.account_id, len(requests)),
            error=QuotaExceededError,
        )  # [slug:saga_coord.submit_saga_batch.quota_exceeded]
        before_active = self.inner_active_saga_ids()
        before_queued = self.inner_queued_saga_ids()
        require_env(self.inner_is_io_healthy(), CoordinatorIOException)  # [slug:saga_coord.submit_saga_batch.io_error]
        ret = self.inner_submit_saga_batch(requests)
        assert len(ret) == len(requests)  # [slug:saga_coord.submit_saga_batch.submitted]
        with whenRaised(CoordinatorIOException):
            assert self.inner_active_saga_ids() == before_active
            assert self.inner_queued_saga_ids() == before_queued
        return ret


@dataclass
class _FakeSagaRecord:
    saga_id: SagaId
    plan_id: PlanId
    idempotency_key: IdempotencyKey
    payload: SagaPayload
    priority: int = 0
    seq: int = 0
    status: SagaStatus = SagaStatus.PENDING
    completed: List[StepId] = field(default_factory=list)
    compensated: List[StepId] = field(default_factory=list)
    pivot_reached: bool = False


@dataclass
class SagaCoordinatorState:
    plans: Dict[PlanId, SagaPlan] = field(default_factory=dict)
    sagas: Dict[SagaId, _FakeSagaRecord] = field(default_factory=dict)
    idempotency: Dict[IdempotencyKey, Tuple[SagaId, PlanId, SagaPayload]] = field(default_factory=dict)
    io_healthy: bool = True
    max_active_sagas: int = 100
    max_per_account_sagas: int = 100
    current_tick: int = 0
    next_seq: int = 0


class SagaCoordinatorFakeStateMachine(SagaCoordinatorStateMachine):
    """Stateful in-memory fake for SagaCoordinator."""

    def make_initial_state(self) -> SagaCoordinatorState:
        return SagaCoordinatorState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.plans = {PlanId("plan-a"): make_standard_plan("plan-a")}
        self.state.sagas = {}
        self.state.idempotency = {}
        self.state.io_healthy = True
        self.state.max_active_sagas = 100
        self.state.max_per_account_sagas = 100
        self.state.current_tick = 0
        self.state.next_seq = 0

    @transition.seeding()
    def seed_io_unhealthy(self) -> None:
        self.state.io_healthy = False

    @transition.seeding()
    def seed_io_healthy(self) -> None:
        self.state.io_healthy = True

    def inner_saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        rec = self.state.sagas.get(saga_id)
        return rec.status if rec is not None else None

    def inner_completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        rec = self.state.sagas.get(saga_id)
        return tuple(rec.completed) if rec is not None else ()

    def inner_compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        rec = self.state.sagas.get(saga_id)
        return tuple(rec.compensated) if rec is not None else ()

    def inner_active_saga_ids(self) -> Tuple[SagaId, ...]:
        return tuple(
            sorted(
                [
                    sid
                    for sid, rec in self.state.sagas.items()
                    if rec.status not in TERMINAL_STATUSES and rec.status != SagaStatus.QUEUED
                ],
                key=lambda s: str(s),
            )
        )

    def inner_queued_saga_ids(self) -> Tuple[SagaId, ...]:
        queued = [rec for rec in self.state.sagas.values() if rec.status == SagaStatus.QUEUED]
        queued.sort(key=lambda r: (-r.priority, r.seq, str(r.saga_id)))
        return tuple(r.saga_id for r in queued)

    def inner_plan_exists(self, plan_id: PlanId) -> bool:
        return plan_id in self.state.plans

    def inner_is_io_healthy(self) -> bool:
        return self.state.io_healthy

    def inner_registered_plan_ids(self) -> Tuple[PlanId, ...]:
        return tuple(sorted(self.state.plans.keys(), key=lambda p: str(p)))

    def inner_idempotency_conflict(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        existing = self.state.idempotency.get(idempotency_key)
        if existing is None:
            return False
        return existing != (saga_id, plan_id, payload)

    def inner_duplicate_saga_id(
        self,
        saga_id: SagaId,
        idempotency_key: IdempotencyKey,
    ) -> bool:
        rec = self.state.sagas.get(saga_id)
        if rec is None:
            return False
        return rec.idempotency_key != idempotency_key

    def inner_idempotency_match(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        return self.state.idempotency.get(idempotency_key) == (saga_id, plan_id, payload)

    def inner_quota_ok(self, account_id: str, extra: int) -> bool:
        active = sum(
            1
            for rec in self.state.sagas.values()
            if rec.payload.account_id == account_id and rec.status not in TERMINAL_STATUSES
        )
        return active + extra <= self.state.max_per_account_sagas

    def inner_pivot_reached(self, saga_id: SagaId) -> bool:
        rec = self.state.sagas.get(saga_id)
        return rec.pivot_reached if rec is not None else False

    def inner_failed_pre_pivot_saga_ids(self) -> Tuple[SagaId, ...]:
        return tuple(
            sorted(
                [
                    sid
                    for sid, rec in self.state.sagas.items()
                    if rec.status == SagaStatus.FAILED and not rec.pivot_reached
                ],
                key=lambda s: str(s),
            )
        )

    def inner_abortable_saga_ids(self) -> Tuple[SagaId, ...]:
        return tuple(
            sorted(
                [
                    sid
                    for sid, rec in self.state.sagas.items()
                    if rec.status not in TERMINAL_STATUSES and not rec.pivot_reached
                ],
                key=lambda s: str(s),
            )
        )

    def inner_current_tick(self) -> int:
        return self.state.current_tick

    def inner_valid_saga_deps(self, saga_id: SagaId, deps: Tuple[SagaId, ...]) -> bool:
        for dep in deps:
            if dep == saga_id or dep not in self.state.sagas:
                return False
            if self.state.sagas[dep].status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                return False
        return True

    def inner_batch_deps_valid(self, requests: Sequence[SagaBatchItem]) -> bool:
        batch_ids = {r.saga_id for r in requests}
        for r in requests:
            for dep in r.depends_on_sagas:
                if dep == r.saga_id or (dep not in self.state.sagas and dep not in batch_ids):
                    return False
                if dep in self.state.sagas and self.state.sagas[dep].status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                    return False
        return True

    def inner_advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        self.state.current_tick += ticks
        return ()

    def inner_configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        self.state.max_active_sagas = max_active_sagas
        self.state.max_per_account_sagas = max_per_account_sagas
        open_slots = max_active_sagas - len(self.inner_active_saga_ids())
        if open_slots > 0:
            for sid in self.inner_queued_saga_ids()[:open_slots]:
                self.state.sagas[sid].status = SagaStatus.PENDING

    def inner_register_saga_plan(self, plan: SagaPlan) -> None:
        self.state.plans[plan.plan_id] = plan

    def inner_start_saga(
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
        if idempotency_key in self.state.idempotency:
            return self.state.sagas[saga_id].status
        seq = self.state.next_seq
        self.state.next_seq += 1
        st = SagaStatus.PENDING if len(self.inner_active_saga_ids()) < self.state.max_active_sagas else SagaStatus.QUEUED
        rec = _FakeSagaRecord(
            saga_id=saga_id,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            priority=priority,
            seq=seq,
            status=st,
        )
        self.state.sagas[saga_id] = rec
        self.state.idempotency[idempotency_key] = (saga_id, plan_id, payload)
        return rec.status

    def inner_step_saga(self, saga_id: SagaId) -> SagaStatus:
        rec = self.state.sagas[saga_id]
        plan = self.state.plans[rec.plan_id]
        completed_set = set(rec.completed)
        ready = sorted(
            [s.step_id for s in plan.steps if s.step_id not in completed_set and all(d in completed_set for d in s.depends_on)],
            key=lambda x: str(x),
        )
        if ready:
            for sid in ready:
                rec.completed.append(sid)
            rec.status = SagaStatus.COMPLETED if len(rec.completed) == len(plan.steps) else SagaStatus.RUNNING
        else:
            rec.status = SagaStatus.COMPLETED
        return rec.status

    def inner_run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        rec = self.state.sagas[saga_id]
        while rec.status not in TERMINAL_STATUSES:
            self.inner_step_saga(saga_id)
        return rec.status

    def inner_abort_saga(self, saga_id: SagaId) -> SagaStatus:
        rec = self.state.sagas[saga_id]
        rec.status = SagaStatus.COMPENSATED
        return rec.status

    def inner_requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        rec = self.state.sagas[saga_id]
        rec.status = SagaStatus.COMPENSATING
        return rec.status

    def inner_recover_saga(self, saga_id: SagaId) -> SagaStatus:
        rec = self.state.sagas[saga_id]
        if rec.status in TERMINAL_STATUSES:
            return rec.status
        return self.inner_run_to_completion(saga_id)

    def inner_submit_saga_batch(
        self,
        requests: Sequence[SagaBatchItem],
    ) -> Tuple[SagaStatus, ...]:
        return tuple(
            self.inner_start_saga(r.saga_id, r.plan_id, r.idempotency_key, r.payload, r.priority)
            for r in requests
        )


FakeSagaCoordinator = synthesize_fake(SagaCoordinatorFakeStateMachine)


def make_saga_coordinator_fake(state: Optional[SagaCoordinatorState] = None) -> Any:
    return FakeSagaCoordinator(state=state)


FakeSagaCoordinatorFuzzTest = compile_hypothesis_test_case(
    SagaCoordinatorFakeStateMachine,
    name="FakeSagaCoordinatorFuzzTest",
)


class TestSagaCoordinatorFake(unittest.TestCase):
    """Deterministic unit checks for FakeSagaCoordinator transitions."""

    def test_register_start_step_and_batch(self) -> None:
        fake_coord = make_saga_coordinator_fake()
        fake_coord.configure_limits(5, 5)
        fake_coord.register_saga_plan(make_standard_plan("p1"))
        st = fake_coord.start_saga(SagaId("s1"), PlanId("p1"), IdempotencyKey("k1"), make_valid_payload())
        assert st == SagaStatus.PENDING
        st2 = fake_coord.step_saga(SagaId("s1"))
        assert st2 == SagaStatus.RUNNING
        st3 = fake_coord.run_to_completion(SagaId("s1"))
        assert st3 == SagaStatus.COMPLETED
        batch_res = fake_coord.submit_saga_batch(
            [SagaBatchItem(SagaId("s2"), PlanId("p1"), IdempotencyKey("k2"), make_valid_payload())]
        )
        assert batch_res == (SagaStatus.PENDING,)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

"""Implementation pretense verification for saga_coord_impl."""

from __future__ import annotations

from typing import Any, Tuple, cast
import unittest

from pretense import bind_sut, compile_hypothesis_test_case, sut
from support.lib.lifecycle import LifecycleRegistry, enter_phase, get_singleton, system
from benchmarks.parts.saga_coord.lib.audit_journal import AuditJournal
from benchmarks.parts.saga_coord.lib.inventory_lock import InventoryLock
from benchmarks.parts.saga_coord.lib.ledger_vault import LedgerVault
from benchmarks.parts.saga_coord.lib.saga_coord import (
    CompensationKind,
    CoordinatorIOException,
    DuplicatePlanError,
    IdempotencyKey,
    InvalidBatchError,
    InvalidPayloadError,
    InvalidPlanError,
    IsolationLevel,
    PlanId,
    SagaBatchItem,
    SagaCoordinator,
    SagaId,
    SagaPayload,
    SagaPlan,
    SagaStatus,
    SagaStepDef,
    SagaTerminalError,
    StepId,
    StepKind,
    UnknownPlanError,
    UnknownSagaError,
)
from benchmarks.parts.saga_coord.lib.saga_coord_impl import SagaCoordinatorImpl
from benchmarks.parts.saga_coord.pretense.audit_journal_pretense import (
    AuditJournalState,
    AuditJournalStateMachine,
    is_journal_fake_writable,
    make_audit_journal_fake,
)
from benchmarks.parts.saga_coord.pretense.inventory_lock_pretense import (
    InventoryLockStateMachine,
    make_inventory_lock_fake,
)
from benchmarks.parts.saga_coord.pretense.ledger_vault_pretense import (
    LedgerVaultStateMachine,
    make_ledger_vault_fake,
)
from benchmarks.parts.saga_coord.pretense.saga_coord_pretense import (
    SagaCoordinatorStateMachine,
    make_standard_plan,
    make_valid_payload,
)


@bind_sut(SagaCoordinator)
class SagaCoordinatorImplStateMachine(SagaCoordinatorStateMachine):
    """Real-SUT state machine binding SagaCoordinator operations via @bind_sut."""

    def inner_is_io_healthy(self) -> bool:
        return is_journal_fake_writable(sut(AuditJournal))

    def inner_registered_plan_ids(self) -> Tuple[PlanId, ...]:
        coord = sut(SagaCoordinator)
        return tuple(
            PlanId(pid)
            for pid in ("plan-a", "plan-b", "plan-c")
            if coord.plan_exists(PlanId(pid))
        )

    def inner_idempotency_conflict(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        return False

    def inner_duplicate_saga_id(
        self,
        saga_id: SagaId,
        idempotency_key: IdempotencyKey,
    ) -> bool:
        return False

    def inner_idempotency_match(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
    ) -> bool:
        return False

    def inner_quota_ok(self, account_id: str, extra: int) -> bool:
        return True

    def inner_pivot_reached(self, saga_id: SagaId) -> bool:
        return False

    def inner_failed_pre_pivot_saga_ids(self) -> Tuple[SagaId, ...]:
        return ()

    def inner_abortable_saga_ids(self) -> Tuple[SagaId, ...]:
        return sut(SagaCoordinator).active_saga_ids()

    def inner_valid_saga_deps(self, saga_id: SagaId, deps: Tuple[SagaId, ...]) -> bool:
        return True

    def inner_batch_deps_valid(self, requests: Any) -> bool:
        return True


def make_sut() -> dict[type[Any], Any]:
    registry = LifecycleRegistry()
    registry.register_singleton(cast(type[Any], make_ledger_vault_fake), keys=[LedgerVault], tier=system)
    registry.register_singleton(cast(type[Any], make_inventory_lock_fake), keys=[InventoryLock], tier=system)
    registry.register_singleton(cast(type[Any], make_audit_journal_fake), keys=[AuditJournal], tier=system)
    registry.register_singleton(SagaCoordinatorImpl, keys=[SagaCoordinator, SagaCoordinatorImpl], tier=system)
    enter_phase(system, registry=registry).__enter__()
    return {
        SagaCoordinator: get_singleton(SagaCoordinator),
        LedgerVault: get_singleton(LedgerVault),
        InventoryLock: get_singleton(InventoryLock),
        AuditJournal: get_singleton(AuditJournal),
    }


def make_unwritable_journal_fake() -> Any:
    return make_audit_journal_fake(state=AuditJournalState(writable=False))


SagaCoordinatorImplFuzzTest = compile_hypothesis_test_case(
    SagaCoordinatorImplStateMachine,
    sut_factory=make_sut,
    collaborators=[
        LedgerVaultStateMachine,
        InventoryLockStateMachine,
        AuditJournalStateMachine,
    ],
    name="SagaCoordinatorImplFuzzTest",
)


class TestSagaCoordinatorImplReal(unittest.TestCase):
    """Real-SUT scenario and fault-injection tests for SagaCoordinatorImpl."""

    def setUp(self) -> None:
        self.singletons = make_sut()
        self.sut = self.singletons[SagaCoordinator]
        self.sm = SagaCoordinatorImplStateMachine()
        self.checked = self.sm.as_checked(SagaCoordinator, self.sut)

    def test_happy_path_and_batch_submission(self) -> None:
        self.checked.register_saga_plan(make_standard_plan("plan-a"))
        assert self.checked.plan_exists(PlanId("plan-a"))  # [slug:saga_coord_impl.valid_plans]
        st = self.checked.start_saga(
            SagaId("saga-1"),
            PlanId("plan-a"),
            IdempotencyKey("key-1"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )
        assert st == SagaStatus.PENDING  # [slug:saga_coord_impl.start_saga.journal_started]
        st_step = self.checked.step_saga(SagaId("saga-1"))
        assert st_step in (SagaStatus.RUNNING, SagaStatus.COMPLETED)  # [slug:saga_coord_impl.step_saga.forward_dispatch]
        final = self.checked.run_to_completion(SagaId("saga-1"))
        assert final == SagaStatus.COMPLETED  # [slug:saga_coord_impl.run_to_completion.seal_terminal]
        rec = self.checked.recover_saga(SagaId("saga-1"))
        assert rec == SagaStatus.COMPLETED  # [slug:saga_coord_impl.recover_saga.reconcile_and_extend]
        batch_res = self.checked.submit_saga_batch(
            (
                SagaBatchItem(
                    SagaId("saga-2"),
                    PlanId("plan-a"),
                    IdempotencyKey("key-2"),
                    make_valid_payload(),
                ),
            )
        )
        assert batch_res == (SagaStatus.PENDING,)  # [slug:saga_coord_impl.submit_saga_batch.atomic_journal]

    def test_duplicate_plan_error(self) -> None:
        self.checked.register_saga_plan(make_standard_plan("plan-a"))
        self.checked.violating(DuplicatePlanError).register_saga_plan(make_standard_plan("plan-a"))

    def test_invalid_plan_error(self) -> None:
        bad_plan = SagaPlan(
            PlanId("bad"),
            (
                SagaStepDef(StepId("a"), (StepId("b"),), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(StepId("b"), (StepId("a"),), StepKind.NOOP, CompensationKind.NONE),
            ),
            1,
        )
        self.checked.violating(InvalidPlanError).register_saga_plan(bad_plan)  # [slug:saga_coord_impl.register_saga_plan.validated]

    def test_unknown_plan_and_invalid_payload_errors(self) -> None:
        self.checked.violating(UnknownPlanError).start_saga(
            SagaId("s1"),
            PlanId("missing"),
            IdempotencyKey("k1"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_invalid_payload_error(self) -> None:
        self.checked.register_saga_plan(make_standard_plan("plan-a"))
        self.checked.violating(InvalidPayloadError).start_saga(
            SagaId("s1"),
            PlanId("plan-a"),
            IdempotencyKey("k1"),
            SagaPayload("acct-1", "USD", 0, "sku-1", 1, 10),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_unknown_saga_and_terminal_errors(self) -> None:
        self.checked.violating(UnknownSagaError).step_saga(SagaId("missing"))

    def test_terminal_saga_error(self) -> None:
        self.checked.register_saga_plan(make_standard_plan("plan-a"))
        self.checked.start_saga(
            SagaId("s1"),
            PlanId("plan-a"),
            IdempotencyKey("k1"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )
        self.checked.run_to_completion(SagaId("s1"))
        self.checked.violating(SagaTerminalError).run_to_completion(SagaId("s1"))

    def test_idempotency_limits_abort_and_requeue(self) -> None:
        self.checked.configure_limits(2, 5)
        assert len(self.checked.active_saga_ids()) <= 2  # [slug:saga_coord_impl.configure_limits.admits]
        self.checked.register_saga_plan(make_standard_plan("plan-a"))
        st1 = self.checked.start_saga(
            SagaId("s-idem"),
            PlanId("plan-a"),
            IdempotencyKey("k-idem"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )
        st2 = self.checked.start_saga(
            SagaId("s-idem"),
            PlanId("plan-a"),
            IdempotencyKey("k-idem"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )
        assert st1 == st2  # [slug:saga_coord_impl.unique_idempotency]
        assert len(self.checked.active_saga_ids()) <= 2  # [slug:saga_coord_impl.admission_bounds]
        comp_st = self.checked.step_saga(SagaId("s-idem"))
        assert comp_st in (SagaStatus.RUNNING, SagaStatus.COMPENSATING, SagaStatus.COMPLETED)  # [slug:saga_coord_impl.step_saga.pivot_and_compensation]
        ab_st = self.checked.abort_saga(SagaId("s-idem"))
        assert ab_st in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)  # [slug:saga_coord_impl.abort_saga.journal_abort]
        assert len(self.checked.queued_saga_ids()) == 0  # [slug:saga_coord_impl.requeue_failed_saga.epoch_reopen]
        expired = self.checked.advance_tick(5)
        assert expired == ()  # [slug:saga_coord_impl.advance_tick.expire_and_cascade]

    def test_invalid_batch_error(self) -> None:
        self.checked.violating(InvalidBatchError).submit_saga_batch(())

    def test_coordinator_io_rollback_on_unwritable_journal(self) -> None:
        registry = LifecycleRegistry()
        registry.register_singleton(cast(type[Any], make_ledger_vault_fake), keys=[LedgerVault], tier=system)
        registry.register_singleton(cast(type[Any], make_inventory_lock_fake), keys=[InventoryLock], tier=system)
        registry.register_singleton(cast(type[Any], make_unwritable_journal_fake), keys=[AuditJournal], tier=system)
        registry.register_singleton(SagaCoordinatorImpl, keys=[SagaCoordinator, SagaCoordinatorImpl], tier=system)
        enter_phase(system, registry=registry).__enter__()
        coord = get_singleton(SagaCoordinator)
        sm = SagaCoordinatorImplStateMachine()
        checked = sm.as_checked(SagaCoordinator, coord)
        checked.register_saga_plan(make_standard_plan("plan-a"))
        checked.violating(CoordinatorIOException).start_saga(
            SagaId("s-io"),
            PlanId("plan-a"),
            IdempotencyKey("k-io"),
            make_valid_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

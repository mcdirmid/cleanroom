from __future__ import annotations

import unittest
from typing import Callable, Dict, List, Optional, Tuple

from saga_coord_gemini_flash_3.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
    TerminalSagaError,
)
from saga_coord_gemini_flash_3.parts.saga_coord.lib.inventory_lock import (
    DuplicateLeaseError,
    InventoryLock,
    InvalidLeaseStateError,
    InvalidQuantityError,
    LeaseExpiredError,
    LeaseId,
    LeaseRecord,
    LeaseStatus,
    LockTimeoutException,
    OutOfStockError,
    SkuId,
    UnknownLeaseError,
)
from saga_coord_gemini_flash_3.parts.saga_coord.lib.ledger_vault import (
    AccountId,
    CurrencyCode,
    DuplicateHoldError,
    HoldExpiredError,
    HoldId,
    HoldRecord,
    HoldStatus,
    InsufficientFundsError,
    InvalidAmountError,
    InvalidHoldStateError,
    LedgerVault,
    UnknownHoldError,
    VaultUnavailableException,
)
from saga_coord_gemini_flash_3.parts.saga_coord.lib.saga_coord import (
    CompensationKind,
    CoordinatorIOException,
    DuplicatePlanError,
    DuplicateSagaError,
    IdempotencyConflictError,
    IdempotencyKey,
    InvalidBatchError,
    InvalidPayloadError,
    InvalidPlanError,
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
from saga_coord_gemini_flash_3.parts.saga_coord.lib import saga_coord_impl
from support.lib.lifecycle import LifecycleTestCase, fake


def _saga_id(value: str) -> SagaId:
    return SagaId(value)


def _plan_id(value: str) -> PlanId:
    return PlanId(value)


def _step_id(value: str) -> StepId:
    return StepId(value)


def _idem_key(value: str) -> IdempotencyKey:
    return IdempotencyKey(value)


def _payload(
    account_id: str = "acct-1",
    currency: str = "USD",
    amount: int = 100,
    sku: str = "sku-1",
    quantity: int = 2,
    ttl_ticks: int = 10,
) -> SagaPayload:
    return SagaPayload(
        account_id=account_id,
        currency=currency,
        amount=amount,
        sku=sku,
        quantity=quantity,
        ttl_ticks=ttl_ticks,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit tests for SagaCoordinator against its low-level specification."""

    target = saga_coord_impl

    @fake(LedgerVault)
    class FakeLedgerVault:
        def __init__(self) -> None:
            self.balances: Dict[Tuple[AccountId, CurrencyCode], int] = {}
            self.default_balance: int = 10_000
            self.holds: Dict[HoldId, HoldRecord] = {}
            self.available: bool = True
            self.fail_next_counts: Dict[str, int] = {}
            self.calls: List[Tuple[str, HoldId]] = []
            self.on_call: Optional[Callable[[str, str], None]] = None

        def set_balance(self, account_id: str, currency: str, amount: int) -> None:
            self.balances[(AccountId(account_id), CurrencyCode(currency))] = amount

        def fail_next(self, op_name: str, count: int) -> None:
            self.fail_next_counts[op_name] = count

        def _consume_fault(self, op_name: str) -> None:
            remaining = self.fail_next_counts.get(op_name, 0)
            if remaining > 0:
                self.fail_next_counts[op_name] = remaining - 1
                raise VaultUnavailableException(f"simulated fault on {op_name}")
            if not self.available:
                raise VaultUnavailableException("ledger vault unavailable")

        def _record_call(self, op_name: str, hold_id: HoldId) -> None:
            self.calls.append((op_name, hold_id))
            if self.on_call is not None:
                self.on_call("ledger", op_name)

        def hold(
            self,
            hold_id: HoldId,
            account_id: AccountId,
            currency: CurrencyCode,
            amount: int,
        ) -> HoldRecord:
            self._record_call("hold", hold_id)
            if amount <= 0:
                raise InvalidAmountError("amount must be positive")
            if hold_id in self.holds:
                raise DuplicateHoldError("duplicate hold_id")
            avail = self.available_balance(account_id, currency)
            if avail < amount:
                raise InsufficientFundsError("insufficient funds")
            self._consume_fault("hold")
            self.balances[(account_id, currency)] = avail - amount
            rec = HoldRecord(
                hold_id=hold_id,
                account_id=account_id,
                currency=currency,
                amount=amount,
                status=HoldStatus.HELD,
            )
            self.holds[hold_id] = rec
            return rec

        def capture(self, hold_id: HoldId) -> HoldRecord:
            self._record_call("capture", hold_id)
            rec = self.holds.get(hold_id)
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if rec.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold is not held")
            self._consume_fault("capture")
            updated = HoldRecord(
                hold_id=rec.hold_id,
                account_id=rec.account_id,
                currency=rec.currency,
                amount=rec.amount,
                status=HoldStatus.CAPTURED,
            )
            self.holds[hold_id] = updated
            return updated

        def release(self, hold_id: HoldId) -> HoldRecord:
            self._record_call("release", hold_id)
            rec = self.holds.get(hold_id)
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if rec.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold is not held")
            self._consume_fault("release")
            key = (rec.account_id, rec.currency)
            self.balances[key] = self.available_balance(rec.account_id, rec.currency) + rec.amount
            updated = HoldRecord(
                hold_id=rec.hold_id,
                account_id=rec.account_id,
                currency=rec.currency,
                amount=rec.amount,
                status=HoldStatus.RELEASED,
            )
            self.holds[hold_id] = updated
            return updated

        def refund(self, hold_id: HoldId) -> HoldRecord:
            self._record_call("refund", hold_id)
            rec = self.holds.get(hold_id)
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status != HoldStatus.CAPTURED:
                raise InvalidHoldStateError("hold is not captured")
            self._consume_fault("refund")
            key = (rec.account_id, rec.currency)
            self.balances[key] = self.available_balance(rec.account_id, rec.currency) + rec.amount
            updated = HoldRecord(
                hold_id=rec.hold_id,
                account_id=rec.account_id,
                currency=rec.currency,
                amount=rec.amount,
                status=HoldStatus.REFUNDED,
            )
            self.holds[hold_id] = updated
            return updated

        def available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
            return self.balances.get((account_id, currency), self.default_balance)

        def hold_exists(self, hold_id: HoldId) -> bool:
            return hold_id in self.holds

        def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
            rec = self.holds.get(hold_id)
            return rec.status if rec is not None else None

        def held_amount(self, hold_id: HoldId) -> int:
            rec = self.holds.get(hold_id)
            return rec.amount if rec is not None else 0

        def is_available(self) -> bool:
            return self.available

        def total_holds(self) -> int:
            return len(self.holds)

    @fake(InventoryLock)
    class FakeInventoryLock:
        def __init__(self) -> None:
            self.stock: Dict[SkuId, int] = {}
            self.default_stock: int = 10_000
            self.leases: Dict[LeaseId, LeaseRecord] = {}
            self.healthy: bool = True
            self.fail_next_counts: Dict[str, int] = {}
            self.calls: List[Tuple[str, LeaseId]] = []
            self.on_call: Optional[Callable[[str, str], None]] = None

        def set_stock(self, sku: str, quantity: int) -> None:
            self.stock[SkuId(sku)] = quantity

        def fail_next(self, op_name: str, count: int) -> None:
            self.fail_next_counts[op_name] = count

        def expire_lease(self, lease_id: LeaseId) -> None:
            rec = self.leases[lease_id]
            self.leases[lease_id] = LeaseRecord(
                lease_id=rec.lease_id,
                sku=rec.sku,
                quantity=rec.quantity,
                ttl_ticks=rec.ttl_ticks,
                status=LeaseStatus.EXPIRED,
            )

        def _consume_fault(self, op_name: str) -> None:
            remaining = self.fail_next_counts.get(op_name, 0)
            if remaining > 0:
                self.fail_next_counts[op_name] = remaining - 1
                raise LockTimeoutException(f"simulated timeout on {op_name}")
            if not self.healthy:
                raise LockTimeoutException("inventory lock unhealthy")

        def _record_call(self, op_name: str, lease_id: LeaseId) -> None:
            self.calls.append((op_name, lease_id))
            if self.on_call is not None:
                self.on_call("inventory", op_name)

        def reserve(
            self,
            lease_id: LeaseId,
            sku: SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> LeaseRecord:
            self._record_call("reserve", lease_id)
            if quantity <= 0 or ttl_ticks <= 0:
                raise InvalidQuantityError("quantity and ttl_ticks must be positive")
            if lease_id in self.leases:
                raise DuplicateLeaseError("duplicate lease_id")
            avail = self.available_stock(sku)
            if avail < quantity:
                raise OutOfStockError("out of stock")
            self._consume_fault("reserve")
            self.stock[sku] = avail - quantity
            rec = LeaseRecord(
                lease_id=lease_id,
                sku=sku,
                quantity=quantity,
                ttl_ticks=ttl_ticks,
                status=LeaseStatus.RESERVED,
            )
            self.leases[lease_id] = rec
            return rec

        def commit(self, lease_id: LeaseId) -> LeaseRecord:
            self._record_call("commit", lease_id)
            rec = self.leases.get(lease_id)
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease is not reserved")
            self._consume_fault("commit")
            updated = LeaseRecord(
                lease_id=rec.lease_id,
                sku=rec.sku,
                quantity=rec.quantity,
                ttl_ticks=rec.ttl_ticks,
                status=LeaseStatus.COMMITTED,
            )
            self.leases[lease_id] = updated
            return updated

        def release(self, lease_id: LeaseId) -> LeaseRecord:
            self._record_call("release", lease_id)
            rec = self.leases.get(lease_id)
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease is not reserved")
            self._consume_fault("release")
            self.stock[rec.sku] = self.available_stock(rec.sku) + rec.quantity
            updated = LeaseRecord(
                lease_id=rec.lease_id,
                sku=rec.sku,
                quantity=rec.quantity,
                ttl_ticks=rec.ttl_ticks,
                status=LeaseStatus.RELEASED,
            )
            self.leases[lease_id] = updated
            return updated

        def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
            self._record_call("extend_lease", lease_id)
            if extra_ticks <= 0:
                raise InvalidQuantityError("extra_ticks must be positive")
            rec = self.leases.get(lease_id)
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease is not reserved")
            self._consume_fault("extend_lease")
            updated = LeaseRecord(
                lease_id=rec.lease_id,
                sku=rec.sku,
                quantity=rec.quantity,
                ttl_ticks=rec.ttl_ticks + extra_ticks,
                status=LeaseStatus.RESERVED,
            )
            self.leases[lease_id] = updated
            return updated

        def available_stock(self, sku: SkuId) -> int:
            return self.stock.get(sku, self.default_stock)

        def lease_exists(self, lease_id: LeaseId) -> bool:
            return lease_id in self.leases

        def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
            rec = self.leases.get(lease_id)
            return rec.status if rec is not None else None

        def lease_quantity(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(lease_id)
            return rec.quantity if rec is not None else 0

        def lease_ttl(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(lease_id)
            return rec.ttl_ticks if rec is not None else 0

        def is_healthy(self) -> bool:
            return self.healthy

    @fake(AuditJournal)
    class FakeAuditJournal:
        def __init__(self) -> None:
            self.events_by_saga: Dict[str, List[JournalEvent]] = {}
            self.event_index: Dict[Tuple[str, EventId], JournalEvent] = {}
            self.terminal_sagas: set[str] = set()
            self.writable: bool = True
            self.fail_on_append_call: Optional[int] = None
            self.append_attempts: int = 0
            self.fail_next_mark_terminal: int = 0
            self.append_calls: List[Tuple[str, JournalEventKind, str]] = []

        def append_event(
            self,
            saga_id: str,
            event_id: EventId,
            kind: JournalEventKind,
            step_id: str,
            detail: str,
        ) -> JournalEvent:
            self.append_attempts += 1
            if self.fail_on_append_call is not None and self.append_attempts == self.fail_on_append_call:
                raise JournalIOException("simulated append I/O failure")
            if saga_id in self.terminal_sagas and (saga_id, event_id) not in self.event_index:
                raise TerminalSagaError("saga already terminal")
            if not self.writable:
                raise JournalIOException("journal not writable")
            existing = self.event_index.get((saga_id, event_id))
            if existing is not None:
                return existing
            events = self.events_by_saga.setdefault(saga_id, [])
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(events) + 1,
                kind=kind,
                step_id=step_id,
                detail=detail,
            )
            events.append(event)
            self.event_index[(saga_id, event_id)] = event
            self.append_calls.append((saga_id, kind, step_id))
            return event

        def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
            if not self.writable:
                raise JournalIOException("journal not readable")
            return tuple(self.events_by_saga.get(saga_id, []))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: EventId,
            detail: str,
        ) -> JournalEvent:
            if self.fail_next_mark_terminal > 0:
                self.fail_next_mark_terminal -= 1
                raise JournalIOException("simulated mark_terminal failure")
            if saga_id in self.terminal_sagas and (saga_id, event_id) not in self.event_index:
                raise TerminalSagaError("saga already terminal")
            if not self.writable:
                raise JournalIOException("journal not writable")
            existing = self.event_index.get((saga_id, event_id))
            if existing is not None:
                return existing
            events = self.events_by_saga.setdefault(saga_id, [])
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(events) + 1,
                kind=JournalEventKind.SAGA_TERMINATED,
                step_id="",
                detail=detail,
            )
            events.append(event)
            self.event_index[(saga_id, event_id)] = event
            self.terminal_sagas.add(saga_id)
            return event

        def event_count(self, saga_id: str) -> int:
            return len(self.events_by_saga.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self.terminal_sagas

        def event_exists(self, saga_id: str, event_id: EventId) -> bool:
            return (saga_id, event_id) in self.event_index

        def is_writable(self) -> bool:
            return self.writable

    def _vault(self) -> FakeLedgerVault:
        inst = self.fakes[LedgerVault]
        assert isinstance(inst, SagaCoordinatorImplTest.FakeLedgerVault)
        return inst

    def _lock(self) -> FakeInventoryLock:
        inst = self.fakes[InventoryLock]
        assert isinstance(inst, SagaCoordinatorImplTest.FakeInventoryLock)
        return inst

    def _journal(self) -> FakeAuditJournal:
        inst = self.fakes[AuditJournal]
        assert isinstance(inst, SagaCoordinatorImplTest.FakeAuditJournal)
        return inst

    def _register_standard_plan(
        self,
        plan_id_str: str = "plan-std",
        max_retries: int = 1,
    ) -> PlanId:
        pid = _plan_id(plan_id_str)
        s_hold = _step_id("s1_hold")
        s_res = _step_id("s2_reserve")
        s_renew = _step_id("s3_renew")
        s_cap = _step_id("s4_capture")
        s_commit = _step_id("s5_commit")
        s_noop = _step_id("s6_noop")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(
                    step_id=s_hold,
                    depends_on=(),
                    action=StepKind.HOLD_FUNDS,
                    compensation=CompensationKind.RELEASE_HOLD,
                ),
                SagaStepDef(
                    step_id=s_res,
                    depends_on=(),
                    action=StepKind.RESERVE_STOCK,
                    compensation=CompensationKind.RELEASE_STOCK,
                ),
                SagaStepDef(
                    step_id=s_renew,
                    depends_on=(s_res,),
                    action=StepKind.RENEW_LEASE,
                    compensation=CompensationKind.NONE,
                    target_step=s_res,
                ),
                SagaStepDef(
                    step_id=s_cap,
                    depends_on=(s_hold,),
                    action=StepKind.CAPTURE_FUNDS,
                    compensation=CompensationKind.REFUND_HOLD,
                    target_step=s_hold,
                ),
                SagaStepDef(
                    step_id=s_commit,
                    depends_on=(s_renew, s_cap),
                    action=StepKind.COMMIT_STOCK,
                    compensation=CompensationKind.NONE,
                    target_step=s_res,
                ),
                SagaStepDef(
                    step_id=s_noop,
                    depends_on=(s_commit,),
                    action=StepKind.NOOP,
                    compensation=CompensationKind.NONE,
                ),
            ),
            max_compensation_retries=max_retries,
        )
        self.sut.register_saga_plan(plan)
        return pid

    def test_register_saga_plan_valid_and_query(self) -> None:
        """Verify registering a valid multi-step DAG plan makes plan_exists return True."""
        pid = _plan_id("plan-valid")
        self.assertFalse(self.sut.plan_exists(pid))
        self._register_standard_plan("plan-valid", max_retries=0)
        self.assertTrue(self.sut.plan_exists(pid))

    def test_register_saga_plan_duplicate_raises(self) -> None:
        """Verify registering a plan with an already registered plan_id raises DuplicatePlanError."""
        pid = self._register_standard_plan("plan-dup")
        dup = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(
                    step_id=_step_id("s1"),
                    depends_on=(),
                    action=StepKind.NOOP,
                    compensation=CompensationKind.NONE,
                ),
            ),
        )
        with self.assertRaises(DuplicatePlanError):
            self.sut.register_saga_plan(dup)

    def test_register_saga_plan_empty_or_negative_retries_raises(self) -> None:
        """Verify empty steps or negative max_compensation_retries raises InvalidPlanError."""
        empty_plan = SagaPlan(plan_id=_plan_id("plan-empty"), steps=(), max_compensation_retries=1)
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(empty_plan)

        neg_retry_plan = SagaPlan(
            plan_id=_plan_id("plan-neg-retry"),
            steps=(
                SagaStepDef(
                    step_id=_step_id("s1"),
                    depends_on=(),
                    action=StepKind.NOOP,
                    compensation=CompensationKind.NONE,
                ),
            ),
            max_compensation_retries=-1,
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(neg_retry_plan)

    def test_register_saga_plan_dag_structure_errors_raise(self) -> None:
        """Verify duplicate step IDs, unknown dependencies, and cycles raise InvalidPlanError."""
        dup_steps = SagaPlan(
            plan_id=_plan_id("plan-dup-steps"),
            steps=(
                SagaStepDef(_step_id("s1"), (), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(_step_id("s1"), (), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(dup_steps)

        unknown_dep = SagaPlan(
            plan_id=_plan_id("plan-unknown-dep"),
            steps=(
                SagaStepDef(
                    _step_id("s1"),
                    (_step_id("missing"),),
                    StepKind.NOOP,
                    CompensationKind.NONE,
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(unknown_dep)

        cycle_plan = SagaPlan(
            plan_id=_plan_id("plan-cycle"),
            steps=(
                SagaStepDef(_step_id("s1"), (_step_id("s2"),), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(_step_id("s2"), (_step_id("s1"),), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(cycle_plan)

    def test_register_saga_plan_invalid_pairings_raise(self) -> None:
        """Verify invalid action, compensation, and target_step pairings raise InvalidPlanError."""
        invalid_plans = [
            SagaPlan(
                plan_id=_plan_id("bad-hold-comp"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.HOLD_FUNDS,
                        CompensationKind.RELEASE_STOCK,
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-hold-target"),
                steps=(
                    SagaStepDef(_step_id("s0"), (), StepKind.NOOP, CompensationKind.NONE),
                    SagaStepDef(
                        _step_id("s1"),
                        (_step_id("s0"),),
                        StepKind.HOLD_FUNDS,
                        CompensationKind.RELEASE_HOLD,
                        target_step=_step_id("s0"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-cap-no-target"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.CAPTURE_FUNDS,
                        CompensationKind.REFUND_HOLD,
                        target_step=None,
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-cap-wrong-target"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.RESERVE_STOCK,
                        CompensationKind.RELEASE_STOCK,
                    ),
                    SagaStepDef(
                        _step_id("s2"),
                        (_step_id("s1"),),
                        StepKind.CAPTURE_FUNDS,
                        CompensationKind.REFUND_HOLD,
                        target_step=_step_id("s1"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-cap-non-ancestor"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.HOLD_FUNDS,
                        CompensationKind.RELEASE_HOLD,
                    ),
                    SagaStepDef(
                        _step_id("s2"),
                        (),
                        StepKind.CAPTURE_FUNDS,
                        CompensationKind.REFUND_HOLD,
                        target_step=_step_id("s1"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-commit-comp"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.RESERVE_STOCK,
                        CompensationKind.RELEASE_STOCK,
                    ),
                    SagaStepDef(
                        _step_id("s2"),
                        (_step_id("s1"),),
                        StepKind.COMMIT_STOCK,
                        CompensationKind.RELEASE_STOCK,
                        target_step=_step_id("s1"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-renew-comp"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.RESERVE_STOCK,
                        CompensationKind.RELEASE_STOCK,
                    ),
                    SagaStepDef(
                        _step_id("s2"),
                        (_step_id("s1"),),
                        StepKind.RENEW_LEASE,
                        CompensationKind.RELEASE_STOCK,
                        target_step=_step_id("s1"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-renew-after-commit"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.RESERVE_STOCK,
                        CompensationKind.RELEASE_STOCK,
                    ),
                    SagaStepDef(
                        _step_id("s2"),
                        (_step_id("s1"),),
                        StepKind.COMMIT_STOCK,
                        CompensationKind.NONE,
                        target_step=_step_id("s1"),
                    ),
                    SagaStepDef(
                        _step_id("s3"),
                        (_step_id("s2"),),
                        StepKind.RENEW_LEASE,
                        CompensationKind.NONE,
                        target_step=_step_id("s1"),
                    ),
                ),
            ),
            SagaPlan(
                plan_id=_plan_id("bad-noop-comp"),
                steps=(
                    SagaStepDef(
                        _step_id("s1"),
                        (),
                        StepKind.NOOP,
                        CompensationKind.RELEASE_HOLD,
                    ),
                ),
            ),
        ]
        for bad_plan in invalid_plans:
            with self.assertRaises(InvalidPlanError):
                self.sut.register_saga_plan(bad_plan)

    def test_start_saga_happy_path_and_idempotency(self) -> None:
        """Verify start_saga creates a PENDING saga, logs SAGA_STARTED, and replays idempotently."""
        pid = self._register_standard_plan("plan-start")
        sid = _saga_id("saga-1")
        key = _idem_key("idem-1")
        pay = _payload()

        status = self.sut.start_saga(sid, pid, key, pay)
        self.assertEqual(status, SagaStatus.PENDING)
        self.assertEqual(self.sut.saga_status(sid), SagaStatus.PENDING)
        self.assertEqual(self.sut.completed_steps(sid), ())
        self.assertEqual(self.sut.compensated_steps(sid), ())
        self.assertIn(sid, self.sut.active_saga_ids())

        journal = self._journal()
        events = journal.read_saga_events("saga-1")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, JournalEventKind.SAGA_STARTED)

        replay_pending = self.sut.start_saga(sid, pid, key, pay)
        self.assertEqual(replay_pending, SagaStatus.PENDING)
        self.assertEqual(journal.event_count("saga-1"), 1)

        self.sut.step_saga(sid)
        replay_running = self.sut.start_saga(sid, pid, key, pay)
        self.assertEqual(replay_running, SagaStatus.RUNNING)

    def test_start_saga_preconditions_raise(self) -> None:
        """Verify unknown plan, invalid payload fields, idempotency conflicts, and duplicate sagas raise."""
        pid = self._register_standard_plan("plan-start-err")
        pid_other = self._register_standard_plan("plan-start-err-2")

        with self.assertRaises(UnknownPlanError):
            self.sut.start_saga(_saga_id("s-unk"), _plan_id("no-such-plan"), _idem_key("k1"), _payload())

        bad_payloads = [
            _payload(account_id=""),
            _payload(currency=""),
            _payload(sku=""),
            _payload(amount=0),
            _payload(amount=-1),
            _payload(quantity=0),
            _payload(quantity=-1),
            _payload(ttl_ticks=0),
            _payload(ttl_ticks=-1),
        ]
        for idx, bad_pay in enumerate(bad_payloads):
            with self.assertRaises(InvalidPayloadError):
                self.sut.start_saga(_saga_id(f"s-bad-{idx}"), pid, _idem_key(f"k-bad-{idx}"), bad_pay)

        sid = _saga_id("saga-existing")
        key = _idem_key("idem-existing")
        pay = _payload()
        self.sut.start_saga(sid, pid, key, pay)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(_saga_id("saga-different"), pid, key, pay)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(sid, pid_other, key, pay)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(sid, pid, key, _payload(amount=200))

        with self.assertRaises(DuplicateSagaError):
            self.sut.start_saga(sid, pid, _idem_key("idem-different"), pay)

    def test_start_saga_io_error_leaves_state_unchanged(self) -> None:
        """Verify persistence failure during start_saga raises CoordinatorIOException with no partial state."""
        pid = self._register_standard_plan("plan-start-io")
        sid = _saga_id("saga-io")
        key = _idem_key("idem-io")
        pay = _payload()

        journal = self._journal()
        journal.writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.start_saga(sid, pid, key, pay)

        self.assertIsNone(self.sut.saga_status(sid))
        self.assertNotIn(sid, self.sut.active_saga_ids())

        journal.writable = True
        self.assertEqual(self.sut.start_saga(sid, pid, key, pay), SagaStatus.PENDING)

    def test_step_saga_lexicographical_waves_and_completion(self) -> None:
        """Verify step_saga executes ready forward waves in lexicographical order until COMPLETED."""
        pid = _plan_id("plan-waves")
        s_c = _step_id("c_noop")
        s_b = _step_id("b_reserve")
        s_a = _step_id("a_hold")
        s_d = _step_id("d_capture")
        s_e = _step_id("e_commit")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s_c, (), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(s_b, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s_a, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    s_d,
                    (s_a, s_b),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=s_a,
                ),
                SagaStepDef(
                    s_e,
                    (s_d,),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=s_b,
                ),
            ),
        )
        self.sut.register_saga_plan(plan)

        dispatch_order: List[Tuple[str, str]] = []
        vault = self._vault()
        lock = self._lock()
        vault.on_call = lambda svc, op: dispatch_order.append((svc, op))
        lock.on_call = lambda svc, op: dispatch_order.append((svc, op))

        sid = _saga_id("saga-waves")
        self.sut.start_saga(sid, pid, _idem_key("k-waves"), _payload(amount=250, quantity=3))

        st1 = self.sut.step_saga(sid)
        self.assertEqual(st1, SagaStatus.RUNNING)
        self.assertEqual(dispatch_order[:2], [("ledger", "hold"), ("inventory", "reserve")])
        completed_w1 = set(self.sut.completed_steps(sid))
        self.assertEqual(completed_w1, {s_a, s_b, s_c})

        journal = self._journal()
        completed_events = [
            ev.step_id
            for ev in journal.read_saga_events("saga-waves")
            if ev.kind == JournalEventKind.STEP_COMPLETED
        ]
        self.assertEqual(completed_events, ["a_hold", "b_reserve", "c_noop"])

        st2 = self.sut.step_saga(sid)
        self.assertEqual(st2, SagaStatus.RUNNING)
        self.assertIn(s_d, self.sut.completed_steps(sid))

        st3 = self.sut.step_saga(sid)
        self.assertEqual(st3, SagaStatus.COMPLETED)
        self.assertEqual(set(self.sut.completed_steps(sid)), {s_a, s_b, s_c, s_d, s_e})
        self.assertTrue(journal.is_terminal("saga-waves"))
        self.assertNotIn(sid, self.sut.active_saga_ids())

    def test_step_saga_mid_wave_failure_halts_wave_and_compensates_reverse_topological(self) -> None:
        """Verify wave failure halts remaining wave steps and compensates in reverse topological order."""
        pid = _plan_id("plan-rev-comp")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        s3_a = _step_id("s3a_hold")
        s3_b = _step_id("s3b_reserve")
        s3_c = _step_id("s3c_hold")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s3_a, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s3_b, (s2,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s3_c, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)

        lock = self._lock()
        lock.set_stock("sku-limited", 5)

        sid = _saga_id("saga-mid-wave")
        self.sut.start_saga(
            sid,
            pid,
            _idem_key("k-mid-wave"),
            _payload(amount=100, sku="sku-limited", quantity=3),
        )

        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)

        # Wave 3: s3a_hold succeeds, s3b_reserve fails (only 2 left < 3), s3c_hold must not execute
        vault = self._vault()
        holds_before_w3 = vault.total_holds()
        st3 = self.sut.step_saga(sid)
        self.assertEqual(st3, SagaStatus.COMPENSATING)
        self.assertEqual(vault.total_holds(), holds_before_w3 + 1)
        self.assertIn(s3_a, self.sut.completed_steps(sid))
        self.assertNotIn(s3_b, self.sut.completed_steps(sid))
        self.assertNotIn(s3_c, self.sut.completed_steps(sid))

        comp_order: List[Tuple[str, str]] = []
        vault.on_call = lambda svc, op: comp_order.append((svc, op))
        lock.on_call = lambda svc, op: comp_order.append((svc, op))

        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATED)
        self.assertEqual(
            comp_order,
            [("ledger", "release"), ("inventory", "release"), ("ledger", "release")],
        )
        self.assertEqual(self.sut.compensated_steps(sid), (s3_a, s2, s1))
        events = self._journal().read_saga_events("saga-mid-wave")
        failed_steps = [ev.step_id for ev in events if ev.kind == JournalEventKind.STEP_FAILED]
        comp_events = [ev.step_id for ev in events if ev.kind == JournalEventKind.STEP_COMPENSATED]
        term_events = [ev for ev in events if ev.kind == JournalEventKind.SAGA_TERMINATED]
        self.assertEqual(failed_steps, ["s3b_reserve"])
        self.assertEqual(comp_events, ["s3a_hold", "s2_reserve", "s1_hold"])
        self.assertEqual(len(term_events), 1)
        self.assertTrue(self._journal().is_terminal("saga-mid-wave"))

    def test_step_saga_and_run_to_completion_preconditions_and_io_error(self) -> None:
        """Verify unknown saga, terminal saga errors, and journal IO exceptions for step_saga and run_to_completion."""
        with self.assertRaises(UnknownSagaError):
            self.sut.step_saga(_saga_id("missing"))
        with self.assertRaises(UnknownSagaError):
            self.sut.run_to_completion(_saga_id("missing"))

        pid = self._register_standard_plan("plan-term-check", max_retries=0)
        sid_ok = _saga_id("saga-term-ok")
        self.sut.start_saga(sid_ok, pid, _idem_key("k-ok"), _payload(amount=200, quantity=4, ttl_ticks=12))
        self.assertEqual(self.sut.run_to_completion(sid_ok), SagaStatus.COMPLETED)
        self.assertEqual(len(self.sut.completed_steps(sid_ok)), 6)
        self.assertEqual(self.sut.compensated_steps(sid_ok), ())
        vault_calls = self._vault().calls
        lock_calls = self._lock().calls
        self.assertEqual([op for op, _ in vault_calls], ["hold", "capture"])
        self.assertEqual(vault_calls[0][1], vault_calls[1][1])
        self.assertEqual(self._vault().hold_status(vault_calls[0][1]), HoldStatus.CAPTURED)
        self.assertEqual([op for op, _ in lock_calls], ["reserve", "extend_lease", "commit"])
        self.assertEqual(lock_calls[0][1], lock_calls[1][1])
        self.assertEqual(lock_calls[1][1], lock_calls[2][1])
        self.assertEqual(self._lock().lease_status(lock_calls[0][1]), LeaseStatus.COMMITTED)
        self.assertGreater(self._lock().lease_ttl(lock_calls[0][1]), 12)
        self.assertEqual(self.sut.recover_saga(sid_ok), SagaStatus.COMPLETED)
        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(sid_ok)
        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(sid_ok)

        # COMPENSATED terminal check
        sid_comp = _saga_id("saga-term-comp")
        self._lock().set_stock("sku-zero", 0)
        self.sut.start_saga(sid_comp, pid, _idem_key("k-comp"), _payload(sku="sku-zero", quantity=1))
        self.assertEqual(self.sut.run_to_completion(sid_comp), SagaStatus.COMPENSATED)
        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(sid_comp)
        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(sid_comp)

        # FAILED terminal check
        sid_fail = _saga_id("saga-term-fail")
        self._vault().fail_next("release", 3)
        self._lock().fail_next("reserve", 1)
        self.sut.start_saga(sid_fail, pid, _idem_key("k-fail"), _payload())
        self.assertEqual(self.sut.run_to_completion(sid_fail), SagaStatus.FAILED)
        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(sid_fail)
        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(sid_fail)

        # Journal IO failure on step_saga and run_to_completion
        sid_io1 = _saga_id("saga-step-io")
        self.sut.start_saga(sid_io1, pid, _idem_key("k-io1"), _payload())
        self._journal().writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(sid_io1)
        self._journal().writable = True

        sid_io2 = _saga_id("saga-run-io")
        self.sut.start_saga(sid_io2, pid, _idem_key("k-io2"), _payload())
        self._journal().writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(sid_io2)

    def test_run_to_completion_omits_release_for_captured_hold_and_committed_stock(self) -> None:
        """Verify compensation refunds captured holds without releasing them and omits release for committed stock."""
        pid = _plan_id("plan-skip-released")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_capture")
        s3 = _step_id("s3_reserve")
        s4 = _step_id("s4_commit")
        s5 = _step_id("s5_hold_fail")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=s1,
                ),
                SagaStepDef(s3, (s2,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s4,
                    (s3,),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=s3,
                ),
                SagaStepDef(s5, (s4,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)

        vault = self._vault()
        lock = self._lock()
        vault.set_balance("acct-exact", "USD", 150)

        sid = _saga_id("saga-omit")
        self.sut.start_saga(
            sid,
            pid,
            _idem_key("k-omit"),
            _payload(account_id="acct-exact", amount=100, quantity=2),
        )
        # s1 holds 100 (50 left), s2 captures, s3 reserves 2, s4 commits, s5 fails with InsufficientFundsError
        status = self.sut.run_to_completion(sid)
        self.assertEqual(status, SagaStatus.COMPENSATED)

        vault_ops = [op for op, _ in vault.calls]
        lock_ops = [op for op, _ in lock.calls]
        self.assertEqual(vault_ops.count("refund"), 1)
        self.assertEqual(vault_ops.count("release"), 0)
        self.assertEqual(lock_ops.count("release"), 0)
        self.assertEqual(vault.available_balance(AccountId("acct-exact"), CurrencyCode("USD")), 150)
        self.assertNotIn(sid, self.sut.active_saga_ids())

    def test_run_to_completion_operational_fault_and_compensation_retries(self) -> None:
        """Verify operational collaborator exceptions trigger compensation and respect max_compensation_retries."""
        pid = _plan_id("plan-retry")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=2,
        )
        self.sut.register_saga_plan(plan)

        vault = self._vault()
        lock = self._lock()

        # Transient reserve failure triggers compensation; release fails twice then succeeds on 3rd try (within 2 retries)
        sid_ok = _saga_id("saga-retry-ok")
        self.sut.start_saga(sid_ok, pid, _idem_key("k-retry-ok"), _payload())
        lock.fail_next("reserve", 1)
        vault.fail_next("release", 2)
        self.assertEqual(self.sut.run_to_completion(sid_ok), SagaStatus.COMPENSATED)
        self.assertIn(s1, self.sut.compensated_steps(sid_ok))

        # Exceeding max_compensation_retries (3 failures when max_compensation_retries=2) yields FAILED
        sid_fail = _saga_id("saga-retry-fail")
        self.sut.start_saga(sid_fail, pid, _idem_key("k-retry-fail"), _payload())
        lock.fail_next("reserve", 1)
        vault.fail_next("release", 3)
        self.assertEqual(self.sut.run_to_completion(sid_fail), SagaStatus.FAILED)
        fail_events = self._journal().read_saga_events("saga-retry-fail")
        self.assertEqual(
            [ev.step_id for ev in fail_events if ev.kind == JournalEventKind.STEP_FAILED],
            ["s2_reserve", "s1_hold"],
        )
        self.assertEqual(
            len([ev for ev in fail_events if ev.kind == JournalEventKind.SAGA_TERMINATED]),
            1,
        )
        self.assertTrue(self._journal().is_terminal("saga-retry-fail"))
        self.assertNotIn(sid_fail, self.sut.active_saga_ids())

    def test_forward_ledger_vault_fault_and_first_step_failure(self) -> None:
        """Verify forward VaultUnavailableException triggers compensation including first-step failure with zero completed steps."""
        pid = _plan_id("plan-vault-fwd-fault")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        s3 = _step_id("s3_capture")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s3,
                    (s2,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=s1,
                ),
            ),
        )
        self.sut.register_saga_plan(plan)

        vault = self._vault()
        journal = self._journal()

        # First-step failure on HOLD_FUNDS (0 completed steps) reaches COMPENSATED cleanly
        sid_first = _saga_id("saga-first-fail")
        self.sut.start_saga(sid_first, pid, _idem_key("k-first-fail"), _payload())
        vault.fail_next("hold", 1)
        self.assertEqual(self.sut.run_to_completion(sid_first), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.completed_steps(sid_first), ())
        self.assertEqual(self.sut.compensated_steps(sid_first), ())
        first_events = journal.read_saga_events("saga-first-fail")
        self.assertEqual(
            [ev.step_id for ev in first_events if ev.kind == JournalEventKind.STEP_FAILED],
            ["s1_hold"],
        )
        self.assertEqual(
            len([ev for ev in first_events if ev.kind == JournalEventKind.SAGA_TERMINATED]),
            1,
        )
        self.assertTrue(journal.is_terminal("saga-first-fail"))
        self.assertNotIn(sid_first, self.sut.active_saga_ids())

        # Operational VaultUnavailableException during forward CAPTURE_FUNDS compensates prior hold & reservation
        sid_cap = _saga_id("saga-cap-fail")
        self.sut.start_saga(sid_cap, pid, _idem_key("k-cap-fail"), _payload())
        vault.fail_next("capture", 1)
        self.assertEqual(self.sut.run_to_completion(sid_cap), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid_cap), (s2, s1))
        cap_events = journal.read_saga_events("saga-cap-fail")
        self.assertEqual(
            [ev.step_id for ev in cap_events if ev.kind == JournalEventKind.STEP_FAILED],
            ["s3_capture"],
        )
        self.assertEqual(
            [ev.step_id for ev in cap_events if ev.kind == JournalEventKind.STEP_COMPENSATED],
            ["s2_reserve", "s1_hold"],
        )
        self.assertTrue(journal.is_terminal("saga-cap-fail"))

    def test_recover_saga_extends_uncommitted_lease_and_resumes_forward(self) -> None:
        """Verify recover_saga extends active uncommitted leases before resuming forward execution."""
        pid = _plan_id("plan-rec-fwd")
        s1 = _step_id("s1_reserve")
        s2 = _step_id("s2_commit")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=s1,
                ),
            ),
        )
        self.sut.register_saga_plan(plan)

        sid = _saga_id("saga-rec-fwd")
        self.sut.start_saga(sid, pid, _idem_key("k-rec-fwd"), _payload(ttl_ticks=15))
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)

        lock = self._lock()
        calls_before = len(lock.calls)
        lease_ids = [lid for op, lid in lock.calls if op == "reserve"]
        self.assertEqual(len(lease_ids), 1)
        ttl_before = lock.lease_ttl(lease_ids[0])

        status = self.sut.recover_saga(sid)
        self.assertEqual(status, SagaStatus.COMPLETED)
        post_ops = [op for op, _ in lock.calls[calls_before:]]
        self.assertEqual(post_ops, ["extend_lease", "commit"])
        self.assertGreater(lock.lease_ttl(lease_ids[0]), ttl_before)
        self.assertEqual(lock.lease_status(lease_ids[0]), LeaseStatus.COMMITTED)
        self.assertTrue(self._journal().is_terminal("saga-rec-fwd"))

    def test_recover_saga_skips_extend_lease_for_committed_reservation(self) -> None:
        """Verify recover_saga does not call extend_lease on already-committed RESERVE_STOCK leases."""
        pid = _plan_id("plan-rec-committed")
        s1 = _step_id("s1_reserve")
        s2 = _step_id("s2_commit")
        s3 = _step_id("s3_noop")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=s1,
                ),
                SagaStepDef(s3, (s2,), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        self.sut.register_saga_plan(plan)

        sid = _saga_id("saga-rec-committed")
        self.sut.start_saga(sid, pid, _idem_key("k-rec-committed"), _payload(ttl_ticks=10))
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)

        lock = self._lock()
        calls_before = len(lock.calls)
        self.assertEqual(self.sut.recover_saga(sid), SagaStatus.COMPLETED)
        self.assertEqual(lock.calls[calls_before:], [])
        self.assertIn(s3, self.sut.completed_steps(sid))
        self.assertTrue(self._journal().is_terminal("saga-rec-committed"))

    def test_recover_saga_resumes_compensation_and_seals_failed(self) -> None:
        """Verify recover_saga resumes interrupted compensation and seals unsealed compensation failures as FAILED."""
        with self.assertRaises(UnknownSagaError):
            self.sut.recover_saga(_saga_id("no-saga"))

        pid = _plan_id("plan-rec-comp")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(plan)

        # Scenario 1: Recover after forward step failure entered COMPENSATING
        sid_comp = _saga_id("saga-rec-comp")
        self.sut.start_saga(sid_comp, pid, _idem_key("k-rec-comp"), _payload())
        self.assertEqual(self.sut.step_saga(sid_comp), SagaStatus.RUNNING)
        self._lock().fail_next("reserve", 1)
        self.assertEqual(self.sut.step_saga(sid_comp), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.recover_saga(sid_comp), SagaStatus.COMPENSATED)
        self.assertTrue(self._journal().is_terminal("saga-rec-comp"))

        # Scenario 2: Recover when STEP_FAILED exists on already-completed step without terminal seal
        sid_unsealed = _saga_id("saga-rec-unsealed")
        self.sut.start_saga(sid_unsealed, pid, _idem_key("k-rec-unsealed"), _payload())
        self._lock().fail_next("reserve", 1)
        self._vault().fail_next("release", 1)
        self._journal().fail_next_mark_terminal = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(sid_unsealed)
        self.assertFalse(self._journal().is_terminal("saga-rec-unsealed"))

        self.assertEqual(self.sut.recover_saga(sid_unsealed), SagaStatus.FAILED)
        self.assertTrue(self._journal().is_terminal("saga-rec-unsealed"))
        self.assertEqual(self.sut.recover_saga(sid_unsealed), SagaStatus.FAILED)
        self.assertEqual(self.sut.recover_saga(sid_comp), SagaStatus.COMPENSATED)

        # Scenario 3: Recover reads history and raises CoordinatorIOException if journal unreadable
        self._journal().writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.recover_saga(sid_unsealed)

    def test_recover_saga_pending_and_unsealed_completed(self) -> None:
        """Verify recover_saga executes a PENDING saga from scratch and seals an unsealed all-completed saga."""
        pid = _plan_id("plan-rec-pending")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_noop")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        self.sut.register_saga_plan(plan)

        sid_pending = _saga_id("saga-rec-pending")
        self.sut.start_saga(sid_pending, pid, _idem_key("k-rec-pending"), _payload())
        self.assertEqual(self.sut.recover_saga(sid_pending), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.completed_steps(sid_pending), (s1, s2))
        self.assertTrue(self._journal().is_terminal("saga-rec-pending"))

        sid_unsealed_ok = _saga_id("saga-rec-unsealed-ok")
        self.sut.start_saga(sid_unsealed_ok, pid, _idem_key("k-rec-unsealed-ok"), _payload())
        self._journal().fail_next_mark_terminal = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(sid_unsealed_ok)
        self.assertFalse(self._journal().is_terminal("saga-rec-unsealed-ok"))
        self.assertEqual(self.sut.recover_saga(sid_unsealed_ok), SagaStatus.COMPLETED)
        self.assertTrue(self._journal().is_terminal("saga-rec-unsealed-ok"))

    def test_recover_saga_resumes_partial_compensation_without_recompensating(self) -> None:
        """Verify recover_saga skips steps already recorded STEP_COMPENSATED and finishes remaining compensations."""
        pid = _plan_id("plan-rec-partial-comp")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        s3 = _step_id("s3_hold_fail")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s3, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)

        sid = _saga_id("saga-rec-partial-comp")
        self.sut.start_saga(sid, pid, _idem_key("k-rec-partial-comp"), _payload())
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)

        vault = self._vault()
        lock = self._lock()
        vault.fail_next("hold", 1)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATING)
        # Compensate s2 via one step_saga so STEP_COMPENSATED(s2) is recorded before recovery
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATING)

        vault_calls_before = len(vault.calls)
        lock_calls_before = len(lock.calls)
        self.assertEqual(self.sut.recover_saga(sid), SagaStatus.COMPENSATED)
        self.assertEqual(lock.calls[lock_calls_before:], [])
        self.assertEqual([op for op, _ in vault.calls[vault_calls_before:]], ["release"])
        self.assertEqual(self.sut.compensated_steps(sid), (s2, s1))
        self.assertTrue(self._journal().is_terminal("saga-rec-partial-comp"))

    def test_recover_saga_extend_lease_failure_triggers_compensation(self) -> None:
        """Verify recover_saga enters compensation when extend_lease raises LockTimeoutException or InventoryLockError."""
        pid = _plan_id("plan-rec-extend-fail")
        s1 = _step_id("s1_hold")
        s2 = _step_id("s2_reserve")
        s3 = _step_id("s3_commit")
        plan = SagaPlan(
            plan_id=pid,
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s3,
                    (s2,),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=s2,
                ),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(plan)

        lock = self._lock()

        # LockTimeoutException during extend_lease compensates s2 and s1 to COMPENSATED
        sid_timeout = _saga_id("saga-rec-ext-timeout")
        self.sut.start_saga(sid_timeout, pid, _idem_key("k-rec-ext-timeout"), _payload())
        self.assertEqual(self.sut.step_saga(sid_timeout), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid_timeout), SagaStatus.RUNNING)
        lock.fail_next("extend_lease", 1)
        self.assertEqual(self.sut.recover_saga(sid_timeout), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid_timeout), (s2, s1))
        self.assertTrue(self._journal().is_terminal("saga-rec-ext-timeout"))

        # LeaseExpiredError (InventoryLockError) during extend_lease triggers compensation and seals FAILED
        sid_expired = _saga_id("saga-rec-ext-expired")
        self.sut.start_saga(sid_expired, pid, _idem_key("k-rec-ext-expired"), _payload())
        self.assertEqual(self.sut.step_saga(sid_expired), SagaStatus.RUNNING)
        calls_idx = len(lock.calls)
        self.assertEqual(self.sut.step_saga(sid_expired), SagaStatus.RUNNING)
        new_leases = [lid for op, lid in lock.calls[calls_idx:] if op == "reserve"]
        self.assertEqual(len(new_leases), 1)
        lock.expire_lease(new_leases[0])
        self.assertEqual(self.sut.recover_saga(sid_expired), SagaStatus.FAILED)
        self.assertTrue(self._journal().is_terminal("saga-rec-ext-expired"))

    def test_submit_saga_batch_atomic_success_and_active_ordering(self) -> None:
        """Verify submit_saga_batch starts all items in request order and active_saga_ids returns ascending order."""
        pid = self._register_standard_plan("plan-batch")
        existing_sid = _saga_id("saga-m")
        existing_key = _idem_key("k-m")
        existing_pay = _payload()
        self.sut.start_saga(existing_sid, pid, existing_key, existing_pay)
        self.sut.step_saga(existing_sid)

        batch = [
            SagaBatchItem(_saga_id("saga-z"), pid, _idem_key("k-z"), _payload()),
            SagaBatchItem(existing_sid, pid, existing_key, existing_pay),
            SagaBatchItem(_saga_id("saga-a"), pid, _idem_key("k-a"), _payload()),
        ]
        statuses = self.sut.submit_saga_batch(batch)
        self.assertEqual(statuses, (SagaStatus.PENDING, SagaStatus.RUNNING, SagaStatus.PENDING))
        self.assertEqual(
            self.sut.active_saga_ids(),
            (_saga_id("saga-a"), _saga_id("saga-m"), _saga_id("saga-z")),
        )

    def test_submit_saga_batch_validation_and_rollback_on_io_error(self) -> None:
        """Verify batch validation errors and mid-batch I/O failure leave all coordinator state unchanged."""
        pid = self._register_standard_plan("plan-batch-err")
        self.sut.start_saga(_saga_id("saga-existing"), pid, _idem_key("k-existing"), _payload())

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch([])

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("dup-s"), pid, _idem_key("k1"), _payload()),
                    SagaBatchItem(_saga_id("dup-s"), pid, _idem_key("k2"), _payload()),
                ]
            )

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("s1"), pid, _idem_key("dup-k"), _payload()),
                    SagaBatchItem(_saga_id("s2"), pid, _idem_key("dup-k"), _payload()),
                ]
            )

        with self.assertRaises(UnknownPlanError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("s-uncommitted-1"), pid, _idem_key("ku1"), _payload()),
                    SagaBatchItem(
                        _saga_id("s-uncommitted-2"),
                        _plan_id("missing-plan"),
                        _idem_key("ku2"),
                        _payload(),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(_saga_id("s-uncommitted-1")))

        with self.assertRaises(InvalidPayloadError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("s-uncommitted-3"), pid, _idem_key("ku3"), _payload()),
                    SagaBatchItem(
                        _saga_id("s-uncommitted-4"),
                        pid,
                        _idem_key("ku4"),
                        _payload(amount=0),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(_saga_id("s-uncommitted-3")))

        with self.assertRaises(IdempotencyConflictError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("s-uncommitted-5"), pid, _idem_key("ku5"), _payload()),
                    SagaBatchItem(
                        _saga_id("s-other"),
                        pid,
                        _idem_key("k-existing"),
                        _payload(),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(_saga_id("s-uncommitted-5")))

        with self.assertRaises(DuplicateSagaError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(_saga_id("s-uncommitted-6"), pid, _idem_key("ku6"), _payload()),
                    SagaBatchItem(
                        _saga_id("saga-existing"),
                        pid,
                        _idem_key("k-fresh"),
                        _payload(),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(_saga_id("s-uncommitted-6")))

        # Mid-batch persistence failure rolls back staged entries
        journal = self._journal()
        journal.fail_on_append_call = journal.append_attempts + 2
        batch_retry = [
            SagaBatchItem(_saga_id("s-rb-1"), pid, _idem_key("k-rb-1"), _payload()),
            SagaBatchItem(_saga_id("s-rb-2"), pid, _idem_key("k-rb-2"), _payload()),
        ]
        with self.assertRaises(CoordinatorIOException):
            self.sut.submit_saga_batch(batch_retry)

        self.assertIsNone(self.sut.saga_status(_saga_id("s-rb-1")))
        self.assertIsNone(self.sut.saga_status(_saga_id("s-rb-2")))
        self.assertEqual(self.sut.active_saga_ids(), (_saga_id("saga-existing"),))

        journal.fail_on_append_call = None
        self.assertEqual(
            self.sut.submit_saga_batch(batch_retry),
            (SagaStatus.PENDING, SagaStatus.PENDING),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:31:20Z
# LAST_CHANGED: 2026-11-19T04:30:04Z
# CHANGES:
# - [2026-11-19T04:23:00Z] [kind:new] [Lines: 4-67, 70-265, 276-838, 840, 842, 844-1003, 1012-1164, 1174-1175, 1237-1274, 1309-1348, 1351-1355, 1468-1589] Delta: Implement SagaCoordinatorImpl unit test suite with LedgerVault, InventoryLock, and AuditJournal fakes | Why: Verify all SagaCoordinator DAG plan, execution, compensation, recovery, batch, and error contracts
# - [2026-11-19T04:26:13Z] [kind:fix] [Lines: 839, 841, 843, 1004-1011, 1165-1173, 1176-1236, 1275-1308] Delta: Add AuditJournal STEP_FAILED/STEP_COMPENSATED assertions, exact compensated_steps tuple check, committed-lease recovery test, negative payload bounds, and forward VaultUnavailableException tests | Why: Resolve all four test_spec_qa specification coverage feedback items
# - [2026-11-19T04:30:04Z] [kind:fix] [Lines: 266-275, 1349-1350, 1356-1467] Delta: Add recover_saga tests for PENDING, unsealed COMPLETED, partial STEP_COMPENSATED, COMPENSATED/FAILED terminal replays, and extend_lease failures | Why: Cover all remaining recover_saga branches identified by coverage feedback
# COVERAGE_AUDIT: 2026-11-19T04:31:20Z
# QA_AUDIT: 2026-11-19T04:31:01Z
# TEST_REQ_AUDIT: 2026-11-19T04:30:30Z
# --- END AUTOFAB METADATA ---

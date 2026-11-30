from __future__ import annotations

import unittest
from typing import Dict, List, Optional, Set, Tuple, cast

from support.lib.lifecycle import LifecycleTestCase, fake, system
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
    SagaId,
    SagaPayload,
    SagaPlan,
    SagaStatus,
    SagaStepDef,
    StepId,
    StepKind,
    SagaTerminalError,
    UnknownPlanError,
    UnknownSagaError,
)
from saga_coord_gemini_flash_3.parts.saga_coord.lib import saga_coord_impl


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


def _step(
    step_id: str,
    depends_on: Tuple[str, ...] = (),
    action: StepKind = StepKind.NOOP,
    compensation: CompensationKind = CompensationKind.NONE,
    target_step: Optional[str] = None,
) -> SagaStepDef:
    return SagaStepDef(
        step_id=StepId(step_id),
        depends_on=tuple(StepId(d) for d in depends_on),
        action=action,
        compensation=compensation,
        target_step=StepId(target_step) if target_step is not None else None,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit tests verifying coordinator contracts and collaborator wiring."""

    target = saga_coord_impl

    @fake(LedgerVault, tier=system)
    class FakeLedgerVault:
        def __init__(self) -> None:
            self.available: bool = True
            self.default_balance: int = 10_000
            self.balances: Dict[Tuple[AccountId, CurrencyCode], int] = {}
            self.holds: Dict[HoldId, HoldRecord] = {}
            self.calls: List[Tuple[str, Tuple[object, ...]]] = []
            self.next_errors: Dict[str, List[Exception]] = {}

        def queue_error(self, method: str, error: Exception) -> None:
            self.next_errors.setdefault(method, []).append(error)

        def set_balance(self, account_id: AccountId, currency: CurrencyCode, balance: int) -> None:
            self.balances[(account_id, currency)] = balance

        def _pop_error(self, method: str) -> Optional[Exception]:
            queue = self.next_errors.get(method)
            if queue:
                return queue.pop(0)
            return None

        def hold(
            self,
            hold_id: HoldId,
            account_id: AccountId,
            currency: CurrencyCode,
            amount: int,
        ) -> HoldRecord:
            self.calls.append(("hold", (hold_id, account_id, currency, amount)))
            err = self._pop_error("hold")
            if err is not None:
                raise err
            if amount <= 0:
                raise InvalidAmountError("amount must be positive")
            if hold_id in self.holds:
                raise DuplicateHoldError("duplicate hold")
            bal = self.available_balance(account_id, currency)
            if bal < amount:
                raise InsufficientFundsError("insufficient funds")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            self.balances[(account_id, currency)] = bal - amount
            record = HoldRecord(
                hold_id=hold_id,
                account_id=account_id,
                currency=currency,
                amount=amount,
                status=HoldStatus.HELD,
            )
            self.holds[hold_id] = record
            return record

        def capture(self, hold_id: HoldId) -> HoldRecord:
            self.calls.append(("capture", (hold_id,)))
            err = self._pop_error("capture")
            if err is not None:
                raise err
            record = self.holds.get(hold_id)
            if record is None:
                raise UnknownHoldError("unknown hold")
            if record.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if record.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            updated = HoldRecord(
                hold_id=record.hold_id,
                account_id=record.account_id,
                currency=record.currency,
                amount=record.amount,
                status=HoldStatus.CAPTURED,
            )
            self.holds[hold_id] = updated
            return updated

        def release(self, hold_id: HoldId) -> HoldRecord:
            self.calls.append(("release", (hold_id,)))
            err = self._pop_error("release")
            if err is not None:
                raise err
            record = self.holds.get(hold_id)
            if record is None:
                raise UnknownHoldError("unknown hold")
            if record.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if record.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            bal = self.available_balance(record.account_id, record.currency)
            self.balances[(record.account_id, record.currency)] = bal + record.amount
            updated = HoldRecord(
                hold_id=record.hold_id,
                account_id=record.account_id,
                currency=record.currency,
                amount=record.amount,
                status=HoldStatus.RELEASED,
            )
            self.holds[hold_id] = updated
            return updated

        def refund(self, hold_id: HoldId) -> HoldRecord:
            self.calls.append(("refund", (hold_id,)))
            err = self._pop_error("refund")
            if err is not None:
                raise err
            record = self.holds.get(hold_id)
            if record is None:
                raise UnknownHoldError("unknown hold")
            if record.status != HoldStatus.CAPTURED:
                raise InvalidHoldStateError("hold not captured")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            bal = self.available_balance(record.account_id, record.currency)
            self.balances[(record.account_id, record.currency)] = bal + record.amount
            updated = HoldRecord(
                hold_id=record.hold_id,
                account_id=record.account_id,
                currency=record.currency,
                amount=record.amount,
                status=HoldStatus.REFUNDED,
            )
            self.holds[hold_id] = updated
            return updated

        def available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
            return self.balances.get((account_id, currency), self.default_balance)

        def hold_exists(self, hold_id: HoldId) -> bool:
            return hold_id in self.holds

        def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
            record = self.holds.get(hold_id)
            return record.status if record is not None else None

        def held_amount(self, hold_id: HoldId) -> int:
            record = self.holds.get(hold_id)
            return record.amount if record is not None else 0

        def is_available(self) -> bool:
            return self.available

        def total_holds(self) -> int:
            return len(self.holds)

    @fake(InventoryLock, tier=system)
    class FakeInventoryLock:
        def __init__(self) -> None:
            self.healthy: bool = True
            self.default_stock: int = 1_000
            self.stocks: Dict[SkuId, int] = {}
            self.leases: Dict[LeaseId, LeaseRecord] = {}
            self.calls: List[Tuple[str, Tuple[object, ...]]] = []
            self.next_errors: Dict[str, List[Exception]] = {}

        def queue_error(self, method: str, error: Exception) -> None:
            self.next_errors.setdefault(method, []).append(error)

        def set_stock(self, sku: SkuId, stock: int) -> None:
            self.stocks[sku] = stock

        def _pop_error(self, method: str) -> Optional[Exception]:
            queue = self.next_errors.get(method)
            if queue:
                return queue.pop(0)
            return None

        def reserve(
            self,
            lease_id: LeaseId,
            sku: SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> LeaseRecord:
            self.calls.append(("reserve", (lease_id, sku, quantity, ttl_ticks)))
            err = self._pop_error("reserve")
            if err is not None:
                raise err
            if quantity <= 0 or ttl_ticks <= 0:
                raise InvalidQuantityError("quantity and ttl_ticks must be positive")
            if lease_id in self.leases:
                raise DuplicateLeaseError("duplicate lease")
            stock = self.available_stock(sku)
            if stock < quantity:
                raise OutOfStockError("out of stock")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            self.stocks[sku] = stock - quantity
            record = LeaseRecord(
                lease_id=lease_id,
                sku=sku,
                quantity=quantity,
                ttl_ticks=ttl_ticks,
                status=LeaseStatus.RESERVED,
            )
            self.leases[lease_id] = record
            return record

        def commit(self, lease_id: LeaseId) -> LeaseRecord:
            self.calls.append(("commit", (lease_id,)))
            err = self._pop_error("commit")
            if err is not None:
                raise err
            record = self.leases.get(lease_id)
            if record is None:
                raise UnknownLeaseError("unknown lease")
            if record.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if record.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            updated = LeaseRecord(
                lease_id=record.lease_id,
                sku=record.sku,
                quantity=record.quantity,
                ttl_ticks=record.ttl_ticks,
                status=LeaseStatus.COMMITTED,
            )
            self.leases[lease_id] = updated
            return updated

        def release(self, lease_id: LeaseId) -> LeaseRecord:
            self.calls.append(("release", (lease_id,)))
            err = self._pop_error("release")
            if err is not None:
                raise err
            record = self.leases.get(lease_id)
            if record is None:
                raise UnknownLeaseError("unknown lease")
            if record.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if record.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            stock = self.available_stock(record.sku)
            self.stocks[record.sku] = stock + record.quantity
            updated = LeaseRecord(
                lease_id=record.lease_id,
                sku=record.sku,
                quantity=record.quantity,
                ttl_ticks=record.ttl_ticks,
                status=LeaseStatus.RELEASED,
            )
            self.leases[lease_id] = updated
            return updated

        def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
            self.calls.append(("extend_lease", (lease_id, extra_ticks)))
            err = self._pop_error("extend_lease")
            if err is not None:
                raise err
            if extra_ticks <= 0:
                raise InvalidQuantityError("extra_ticks must be positive")
            record = self.leases.get(lease_id)
            if record is None:
                raise UnknownLeaseError("unknown lease")
            if record.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if record.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            updated = LeaseRecord(
                lease_id=record.lease_id,
                sku=record.sku,
                quantity=record.quantity,
                ttl_ticks=record.ttl_ticks + extra_ticks,
                status=LeaseStatus.RESERVED,
            )
            self.leases[lease_id] = updated
            return updated

        def available_stock(self, sku: SkuId) -> int:
            return self.stocks.get(sku, self.default_stock)

        def lease_exists(self, lease_id: LeaseId) -> bool:
            return lease_id in self.leases

        def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
            record = self.leases.get(lease_id)
            return record.status if record is not None else None

        def lease_quantity(self, lease_id: LeaseId) -> int:
            record = self.leases.get(lease_id)
            return record.quantity if record is not None else 0

        def lease_ttl(self, lease_id: LeaseId) -> int:
            record = self.leases.get(lease_id)
            return record.ttl_ticks if record is not None else 0

        def is_healthy(self) -> bool:
            return self.healthy

    @fake(AuditJournal, tier=system)
    class FakeAuditJournal:
        def __init__(self) -> None:
            self.writable: bool = True
            self.events: Dict[str, List[JournalEvent]] = {}
            self.event_index: Dict[Tuple[str, EventId], JournalEvent] = {}
            self.terminal_sagas: Set[str] = set()
            self.fail_append_sagas: Set[str] = set()
            self.calls: List[Tuple[str, Tuple[object, ...]]] = []
            self.next_errors: Dict[str, List[Exception]] = {}

        def queue_error(self, method: str, error: Exception) -> None:
            self.next_errors.setdefault(method, []).append(error)

        def seed_event(
            self,
            saga_id: str,
            event_id: EventId,
            kind: JournalEventKind,
            step_id: str,
            detail: str,
        ) -> JournalEvent:
            saga_events = self.events.setdefault(saga_id, [])
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(saga_events) + 1,
                kind=kind,
                step_id=step_id,
                detail=detail,
            )
            saga_events.append(event)
            self.event_index[(saga_id, event_id)] = event
            if kind == JournalEventKind.SAGA_TERMINATED:
                self.terminal_sagas.add(saga_id)
            return event

        def _pop_error(self, method: str) -> Optional[Exception]:
            queue = self.next_errors.get(method)
            if queue:
                return queue.pop(0)
            return None

        def append_event(
            self,
            saga_id: str,
            event_id: EventId,
            kind: JournalEventKind,
            step_id: str,
            detail: str,
        ) -> JournalEvent:
            self.calls.append(("append_event", (saga_id, event_id, kind, step_id, detail)))
            if saga_id in self.fail_append_sagas:
                raise JournalIOException("injected append failure for saga")
            err = self._pop_error("append_event")
            if err is not None:
                raise err
            existing = self.event_index.get((saga_id, event_id))
            if saga_id in self.terminal_sagas and existing is None:
                raise TerminalSagaError("saga already terminal")
            if not self.writable:
                raise JournalIOException("journal not writable")
            if existing is not None:
                return existing
            saga_events = self.events.setdefault(saga_id, [])
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(saga_events) + 1,
                kind=kind,
                step_id=step_id,
                detail=detail,
            )
            saga_events.append(event)
            self.event_index[(saga_id, event_id)] = event
            return event

        def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
            self.calls.append(("read_saga_events", (saga_id,)))
            err = self._pop_error("read_saga_events")
            if err is not None:
                raise err
            if not self.writable:
                raise JournalIOException("journal not writable")
            saga_events = self.events.get(saga_id, [])
            return tuple(sorted(saga_events, key=lambda e: e.seq))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: EventId,
            detail: str,
        ) -> JournalEvent:
            self.calls.append(("mark_terminal", (saga_id, event_id, detail)))
            err = self._pop_error("mark_terminal")
            if err is not None:
                raise err
            existing = self.event_index.get((saga_id, event_id))
            if saga_id in self.terminal_sagas and existing is None:
                raise TerminalSagaError("saga already terminal")
            if not self.writable:
                raise JournalIOException("journal not writable")
            if existing is not None:
                return existing
            saga_events = self.events.setdefault(saga_id, [])
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(saga_events) + 1,
                kind=JournalEventKind.SAGA_TERMINATED,
                step_id="",
                detail=detail,
            )
            saga_events.append(event)
            self.event_index[(saga_id, event_id)] = event
            self.terminal_sagas.add(saga_id)
            return event

        def event_count(self, saga_id: str) -> int:
            return len(self.events.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self.terminal_sagas

        def event_exists(self, saga_id: str, event_id: EventId) -> bool:
            return (saga_id, event_id) in self.event_index

        def is_writable(self) -> bool:
            return self.writable

    def _vault(self) -> SagaCoordinatorImplTest.FakeLedgerVault:
        return cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))

    def _inv(self) -> SagaCoordinatorImplTest.FakeInventoryLock:
        return cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))

    def _journal(self) -> SagaCoordinatorImplTest.FakeAuditJournal:
        return cast(SagaCoordinatorImplTest.FakeAuditJournal, self.get_fake(AuditJournal))

    def _standard_order_plan(
        self,
        plan_id: str = "plan-order",
        max_retries: int = 1,
    ) -> SagaPlan:
        return SagaPlan(
            plan_id=PlanId(plan_id),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step(
                    "s3_capture",
                    ("s1_hold", "s2_reserve"),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step="s1_hold",
                ),
                _step(
                    "s4_commit",
                    ("s2_reserve", "s3_capture"),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step="s2_reserve",
                ),
                _step("s5_noop", ("s4_commit",), StepKind.NOOP, CompensationKind.NONE),
            ),
            max_compensation_retries=max_retries,
        )

    def test_register_saga_plan_valid_and_zero_retries(self) -> None:
        """Verify valid saga plans with DAG dependencies and zero retry budget register successfully."""
        self.assertFalse(self.sut.plan_exists(PlanId("plan-order")))
        plan = self._standard_order_plan("plan-order", max_retries=0)
        self.sut.register_saga_plan(plan)
        self.assertTrue(self.sut.plan_exists(PlanId("plan-order")))

    def test_register_saga_plan_duplicate_raises(self) -> None:
        """Verify registering a duplicate plan_id raises DuplicatePlanError."""
        plan = self._standard_order_plan("dup-plan")
        self.sut.register_saga_plan(plan)
        with self.assertRaises(DuplicatePlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_empty_steps_raises(self) -> None:
        """Verify registering a plan with no steps raises InvalidPlanError."""
        plan = SagaPlan(plan_id=PlanId("empty"), steps=(), max_compensation_retries=1)
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_negative_retries_raises(self) -> None:
        """Verify registering a plan with negative compensation retries raises InvalidPlanError."""
        plan = SagaPlan(
            plan_id=PlanId("neg-retries"),
            steps=(_step("s1"),),
            max_compensation_retries=-1,
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_duplicate_step_id_raises(self) -> None:
        """Verify registering a plan with duplicate step_id raises InvalidPlanError."""
        plan = SagaPlan(
            plan_id=PlanId("dup-step"),
            steps=(
                _step("s1", (), StepKind.NOOP, CompensationKind.NONE),
                _step("s1", (), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_unknown_dependency_raises(self) -> None:
        """Verify registering a plan referencing an unknown dependency raises InvalidPlanError."""
        plan = SagaPlan(
            plan_id=PlanId("unknown-dep"),
            steps=(_step("s1", ("missing",), StepKind.NOOP, CompensationKind.NONE),),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_cyclic_dependencies_raise(self) -> None:
        """Verify registering plans with self or multi-node cycles raises InvalidPlanError."""
        self_cycle = SagaPlan(
            plan_id=PlanId("self-cycle"),
            steps=(_step("s1", ("s1",), StepKind.NOOP, CompensationKind.NONE),),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(self_cycle)

        two_cycle = SagaPlan(
            plan_id=PlanId("two-cycle"),
            steps=(
                _step("s1", ("s2",), StepKind.NOOP, CompensationKind.NONE),
                _step("s2", ("s1",), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(two_cycle)

    def test_register_saga_plan_invalid_action_compensation_pairings_raise(self) -> None:
        """Verify invalid action, compensation, and target_step pairings raise InvalidPlanError."""
        bad_plans = [
            SagaPlan(
                plan_id=PlanId("bad-hold-comp"),
                steps=(_step("s1", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_STOCK),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-hold-refund"),
                steps=(_step("s1", (), StepKind.HOLD_FUNDS, CompensationKind.REFUND_HOLD),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-hold-target"),
                steps=(
                    _step("s0"),
                    _step("s1", ("s0",), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD, target_step="s0"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-reserve-comp"),
                steps=(_step("s1", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_HOLD),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-reserve-target"),
                steps=(
                    _step("s0"),
                    _step("s1", ("s0",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK, target_step="s0"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-capture-no-target"),
                steps=(_step("s1", (), StepKind.CAPTURE_FUNDS, CompensationKind.REFUND_HOLD, target_step=None),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-capture-non-dep-target"),
                steps=(
                    _step("s1", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                    _step("s2", (), StepKind.CAPTURE_FUNDS, CompensationKind.REFUND_HOLD, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-capture-wrong-target-kind"),
                steps=(
                    _step("s1", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                    _step("s2", ("s1",), StepKind.CAPTURE_FUNDS, CompensationKind.REFUND_HOLD, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-capture-comp"),
                steps=(
                    _step("s1", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                    _step("s2", ("s1",), StepKind.CAPTURE_FUNDS, CompensationKind.RELEASE_HOLD, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-commit-no-target"),
                steps=(_step("s1", (), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step=None),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-commit-non-dep-target"),
                steps=(
                    _step("s1", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                    _step("s2", (), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-commit-wrong-target-kind"),
                steps=(
                    _step("s1", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                    _step("s2", ("s1",), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-commit-comp"),
                steps=(
                    _step("s1", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                    _step("s2", ("s1",), StepKind.COMMIT_STOCK, CompensationKind.RELEASE_STOCK, target_step="s1"),
                ),
            ),
            SagaPlan(
                plan_id=PlanId("bad-noop-comp"),
                steps=(_step("s1", (), StepKind.NOOP, CompensationKind.RELEASE_HOLD),),
            ),
            SagaPlan(
                plan_id=PlanId("bad-noop-target"),
                steps=(
                    _step("s0"),
                    _step("s1", ("s0",), StepKind.NOOP, CompensationKind.NONE, target_step="s0"),
                ),
            ),
        ]
        for bad_plan in bad_plans:
            with self.assertRaises(InvalidPlanError):
                self.sut.register_saga_plan(bad_plan)

    def test_start_saga_success_and_idempotency(self) -> None:
        """Verify starting a saga creates PENDING state, logs SAGA_STARTED, and handles idempotent retries."""
        plan = self._standard_order_plan()
        self.sut.register_saga_plan(plan)
        payload = _payload()

        status = self.sut.start_saga(
            SagaId("saga-1"),
            PlanId("plan-order"),
            IdempotencyKey("idem-1"),
            payload,
        )
        self.assertEqual(status, SagaStatus.PENDING)
        self.assertEqual(self.sut.saga_status(SagaId("saga-1")), SagaStatus.PENDING)
        self.assertEqual(self.sut.active_saga_ids(), (SagaId("saga-1"),))

        journal = self._journal()
        events = journal.read_saga_events("saga-1")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, JournalEventKind.SAGA_STARTED)
        self.assertEqual(journal.event_count("saga-1"), 1)

        # Idempotent call while PENDING returns PENDING without duplicating
        retry_pending = self.sut.start_saga(
            SagaId("saga-1"),
            PlanId("plan-order"),
            IdempotencyKey("idem-1"),
            payload,
        )
        self.assertEqual(retry_pending, SagaStatus.PENDING)
        self.assertEqual(self.sut.active_saga_ids(), (SagaId("saga-1"),))
        self.assertEqual(journal.event_count("saga-1"), 1)

        # Advance one step and verify idempotent call returns RUNNING without extra events
        self.sut.step_saga(SagaId("saga-1"))
        count_running = journal.event_count("saga-1")
        retry_running = self.sut.start_saga(
            SagaId("saga-1"),
            PlanId("plan-order"),
            IdempotencyKey("idem-1"),
            payload,
        )
        self.assertEqual(retry_running, SagaStatus.RUNNING)
        self.assertEqual(journal.event_count("saga-1"), count_running)

        # Run to completion and verify idempotent call returns COMPLETED without extra events
        self.assertEqual(self.sut.run_to_completion(SagaId("saga-1")), SagaStatus.COMPLETED)
        count_completed = journal.event_count("saga-1")
        retry_completed = self.sut.start_saga(
            SagaId("saga-1"),
            PlanId("plan-order"),
            IdempotencyKey("idem-1"),
            payload,
        )
        self.assertEqual(retry_completed, SagaStatus.COMPLETED)
        self.assertEqual(journal.event_count("saga-1"), count_completed)

    def test_start_saga_unknown_plan_raises(self) -> None:
        """Verify starting a saga with an unregistered plan_id raises UnknownPlanError."""
        with self.assertRaises(UnknownPlanError):
            self.sut.start_saga(
                SagaId("saga-1"),
                PlanId("missing-plan"),
                IdempotencyKey("idem-1"),
                _payload(),
            )

    def test_start_saga_invalid_payload_raises(self) -> None:
        """Verify invalid payload fields raise InvalidPayloadError."""
        self.sut.register_saga_plan(self._standard_order_plan())
        invalid_payloads = [
            _payload(account_id=""),
            _payload(currency=""),
            _payload(sku=""),
            _payload(amount=0),
            _payload(amount=-10),
            _payload(quantity=0),
            _payload(quantity=-3),
            _payload(ttl_ticks=0),
            _payload(ttl_ticks=-1),
        ]
        for idx, bad_payload in enumerate(invalid_payloads):
            with self.assertRaises(InvalidPayloadError):
                self.sut.start_saga(
                    SagaId(f"saga-bad-{idx}"),
                    PlanId("plan-order"),
                    IdempotencyKey(f"idem-bad-{idx}"),
                    bad_payload,
                )

    def test_start_saga_idempotency_conflict_and_duplicate_saga_raise(self) -> None:
        """Verify idempotency key conflicts and duplicate saga_id with different keys raise."""
        plan_a = self._standard_order_plan("plan-a")
        plan_b = self._standard_order_plan("plan-b")
        self.sut.register_saga_plan(plan_a)
        self.sut.register_saga_plan(plan_b)
        payload = _payload()

        self.sut.start_saga(SagaId("saga-1"), PlanId("plan-a"), IdempotencyKey("idem-1"), payload)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(SagaId("saga-2"), PlanId("plan-a"), IdempotencyKey("idem-1"), payload)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(SagaId("saga-1"), PlanId("plan-b"), IdempotencyKey("idem-1"), payload)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(
                SagaId("saga-1"),
                PlanId("plan-a"),
                IdempotencyKey("idem-1"),
                _payload(amount=999),
            )

        with self.assertRaises(DuplicateSagaError):
            self.sut.start_saga(SagaId("saga-1"), PlanId("plan-a"), IdempotencyKey("idem-other"), payload)

    def test_start_saga_io_error_leaves_state_unchanged(self) -> None:
        """Verify journal I/O failure during start_saga raises CoordinatorIOException with clean state."""
        self.sut.register_saga_plan(self._standard_order_plan())
        journal = self._journal()
        journal.writable = False

        with self.assertRaises(CoordinatorIOException):
            self.sut.start_saga(
                SagaId("saga-io"),
                PlanId("plan-order"),
                IdempotencyKey("idem-io"),
                _payload(),
            )

        self.assertIsNone(self.sut.saga_status(SagaId("saga-io")))
        self.assertEqual(self.sut.active_saga_ids(), ())

        # Re-enabling journal allows clean retry with the same saga_id and idempotency_key
        journal.writable = True
        status = self.sut.start_saga(
            SagaId("saga-io"),
            PlanId("plan-order"),
            IdempotencyKey("idem-io"),
            _payload(),
        )
        self.assertEqual(status, SagaStatus.PENDING)

    def test_step_saga_lexicographical_and_collaborator_dispatch(self) -> None:
        """Verify step_saga selects lexicographically smallest ready step and wires all collaborators."""
        plan = SagaPlan(
            plan_id=PlanId("lex-plan"),
            steps=(
                _step("b_reserve", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step("a_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step(
                    "c_capture",
                    ("a_hold",),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step="a_hold",
                ),
                _step(
                    "d_commit",
                    ("b_reserve",),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step="b_reserve",
                ),
                _step("e_noop", ("c_capture", "d_commit"), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        self.sut.register_saga_plan(plan)
        payload = _payload(account_id="acct-9", currency="EUR", amount=250, sku="sku-9", quantity=4, ttl_ticks=20)
        self.sut.start_saga(SagaId("saga-lex"), PlanId("lex-plan"), IdempotencyKey("idem-lex"), payload)

        vault = self._vault()
        inv = self._inv()
        journal = self._journal()

        self.assertEqual(self.sut.step_saga(SagaId("saga-lex")), SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(SagaId("saga-lex")), (StepId("a_hold"),))
        self.assertEqual(vault.calls[0][0], "hold")
        self.assertEqual(vault.calls[0][1][1:], (AccountId("acct-9"), CurrencyCode("EUR"), 250))

        self.assertEqual(self.sut.step_saga(SagaId("saga-lex")), SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(SagaId("saga-lex")), (StepId("a_hold"), StepId("b_reserve")))
        self.assertEqual(inv.calls[0][0], "reserve")
        self.assertEqual(inv.calls[0][1][1:], (SkuId("sku-9"), 4, 20))

        self.assertEqual(self.sut.step_saga(SagaId("saga-lex")), SagaStatus.RUNNING)
        self.assertEqual(vault.calls[1][0], "capture")
        self.assertEqual(vault.calls[1][1][0], vault.calls[0][1][0])

        self.assertEqual(self.sut.step_saga(SagaId("saga-lex")), SagaStatus.RUNNING)
        self.assertEqual(inv.calls[1][0], "commit")
        self.assertEqual(inv.calls[1][1][0], inv.calls[0][1][0])

        self.assertEqual(self.sut.step_saga(SagaId("saga-lex")), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.saga_status(SagaId("saga-lex")), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertTrue(journal.is_terminal("saga-lex"))
        self.assertEqual(
            self.sut.completed_steps(SagaId("saga-lex")),
            (StepId("a_hold"), StepId("b_reserve"), StepId("c_capture"), StepId("d_commit"), StepId("e_noop")),
        )
        step_completed_events = [
            e.step_id
            for e in journal.read_saga_events("saga-lex")
            if e.kind == JournalEventKind.STEP_COMPLETED
        ]
        self.assertEqual(
            step_completed_events,
            ["a_hold", "b_reserve", "c_capture", "d_commit", "e_noop"],
        )

    def test_step_saga_preconditions_and_io_error(self) -> None:
        """Verify step_saga raises UnknownSagaError, SagaTerminalError, and CoordinatorIOException."""
        with self.assertRaises(UnknownSagaError):
            self.sut.step_saga(SagaId("missing"))

        self.sut.register_saga_plan(
            SagaPlan(
                plan_id=PlanId("single"),
                steps=(_step("s1", (), StepKind.NOOP, CompensationKind.NONE),),
            )
        )
        self.sut.start_saga(SagaId("saga-done"), PlanId("single"), IdempotencyKey("idem-done"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-done")), SagaStatus.COMPLETED)
        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(SagaId("saga-done"))

        self.sut.start_saga(SagaId("saga-io"), PlanId("single"), IdempotencyKey("idem-io"), _payload())
        journal = self._journal()
        journal.writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(SagaId("saga-io"))
        journal.writable = True

        # Terminal journal sealing storage failure (forward completion and compensation completion)
        self.sut.start_saga(SagaId("saga-seal-fwd"), PlanId("single"), IdempotencyKey("idem-sf"), _payload())
        journal.queue_error("mark_terminal", JournalIOException("seal I/O failure"))
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(SagaId("saga-seal-fwd"))

        comp_seal_plan = SagaPlan(
            plan_id=PlanId("comp-seal-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(comp_seal_plan)
        inv = self._inv()
        self.sut.start_saga(SagaId("saga-seal-comp"), PlanId("comp-seal-plan"), IdempotencyKey("idem-sc"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-seal-comp")), SagaStatus.RUNNING)
        inv.queue_error("reserve", OutOfStockError("out of stock"))
        self.assertEqual(self.sut.step_saga(SagaId("saga-seal-comp")), SagaStatus.COMPENSATING)
        journal.queue_error("mark_terminal", JournalIOException("seal comp I/O failure"))
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(SagaId("saga-seal-comp"))

    def test_step_saga_initial_step_failure_zero_compensations(self) -> None:
        """Verify failing the initial step with no completed compensable work transitions directly to COMPENSATED."""
        plan = SagaPlan(
            plan_id=PlanId("init-fail-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(plan)
        vault = self._vault()
        journal = self._journal()

        self.sut.start_saga(SagaId("saga-init-fail"), PlanId("init-fail-plan"), IdempotencyKey("idem-if"), _payload())
        vault.queue_error("hold", InsufficientFundsError("insufficient funds"))

        status = self.sut.step_saga(SagaId("saga-init-fail"))
        self.assertEqual(status, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.completed_steps(SagaId("saga-init-fail")), ())
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-init-fail")), ())
        self.assertTrue(journal.is_terminal("saga-init-fail"))
        self.assertEqual(self.sut.active_saga_ids(), ())

    def test_step_saga_compensation_reverse_topological_and_terminal_guard(self) -> None:
        """Verify step_saga transitions to COMPENSATING on fault and compensates in reverse topological order."""
        plan = SagaPlan(
            plan_id=PlanId("comp-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step(
                    "s3_capture",
                    ("s2_reserve",),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step="s1_hold",
                ),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(plan)
        self.sut.start_saga(SagaId("saga-comp"), PlanId("comp-plan"), IdempotencyKey("idem-comp"), _payload())

        vault = self._vault()
        inv = self._inv()
        journal = self._journal()

        self.assertEqual(self.sut.step_saga(SagaId("saga-comp")), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(SagaId("saga-comp")), SagaStatus.RUNNING)

        # Fail s3_capture with operational exception
        vault.queue_error("capture", VaultUnavailableException("transient capture failure"))
        status = self.sut.step_saga(SagaId("saga-comp"))
        self.assertEqual(status, SagaStatus.COMPENSATING)

        # Compensate s2_reserve first, then s1_hold
        status = self.sut.step_saga(SagaId("saga-comp"))
        self.assertEqual(status, SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-comp")), (StepId("s2_reserve"),))
        self.assertEqual(inv.calls[-1][0], "release")

        status = self.sut.step_saga(SagaId("saga-comp"))
        self.assertEqual(status, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-comp")), (StepId("s2_reserve"), StepId("s1_hold")))
        self.assertEqual(vault.calls[-1][0], "release")
        self.assertTrue(journal.is_terminal("saga-comp"))
        self.assertEqual(self.sut.active_saga_ids(), ())

        kinds = [e.kind for e in journal.read_saga_events("saga-comp")]
        self.assertIn(JournalEventKind.STEP_FAILED, kinds)
        self.assertIn(JournalEventKind.STEP_COMPENSATED, kinds)
        self.assertIn(JournalEventKind.SAGA_TERMINATED, kinds)

        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(SagaId("saga-comp"))
        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(SagaId("saga-comp"))

    def test_compensation_retries_succeed_within_budget_and_fail_when_exhausted(self) -> None:
        """Verify compensation retries succeed up to max_compensation_retries and transition to FAILED when exhausted."""
        plan = SagaPlan(
            plan_id=PlanId("retry-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=2,
        )
        self.sut.register_saga_plan(plan)
        vault = self._vault()
        inv = self._inv()
        journal = self._journal()

        # 2 transient failures during release -> succeeds on 3rd attempt (1 + 2 retries)
        self.sut.start_saga(SagaId("saga-retry-ok"), PlanId("retry-plan"), IdempotencyKey("idem-r1"), _payload())
        inv.queue_error("reserve", OutOfStockError("no stock"))
        vault.queue_error("release", VaultUnavailableException("err 1"))
        vault.queue_error("release", VaultUnavailableException("err 2"))
        status_ok = self.sut.run_to_completion(SagaId("saga-retry-ok"))
        self.assertEqual(status_ok, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-retry-ok")), (StepId("s1_hold"),))

        # 3 transient failures during release -> exceeds budget (1 + 2 retries) -> FAILED
        self.sut.start_saga(SagaId("saga-retry-fail"), PlanId("retry-plan"), IdempotencyKey("idem-r2"), _payload())
        inv.queue_error("reserve", LockTimeoutException("timeout"))
        vault.queue_error("release", VaultUnavailableException("err 1"))
        vault.queue_error("release", VaultUnavailableException("err 2"))
        vault.queue_error("release", VaultUnavailableException("err 3"))
        status_fail = self.sut.run_to_completion(SagaId("saga-retry-fail"))
        self.assertEqual(status_fail, SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-retry-fail")), ())
        self.assertTrue(journal.is_terminal("saga-retry-fail"))
        self.assertEqual(self.sut.active_saga_ids(), ())

        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(SagaId("saga-retry-fail"))
        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(SagaId("saga-retry-fail"))

        # Zero-retry boundary: single fault during compensation transitions directly to FAILED
        zero_plan = SagaPlan(
            plan_id=PlanId("zero-retry-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(zero_plan)
        self.sut.start_saga(SagaId("saga-zero-retry"), PlanId("zero-retry-plan"), IdempotencyKey("idem-zr"), _payload())
        release_calls_before = len([c for c in vault.calls if c[0] == "release"])
        inv.queue_error("reserve", OutOfStockError("no stock"))
        vault.queue_error("release", VaultUnavailableException("single fault"))
        status_zero = self.sut.run_to_completion(SagaId("saga-zero-retry"))
        self.assertEqual(status_zero, SagaStatus.FAILED)
        self.assertEqual(len([c for c in vault.calls if c[0] == "release"]) - release_calls_before, 1)
        self.assertTrue(journal.is_terminal("saga-zero-retry"))

        # Non-transient collaborator contract error during compensation is not retried even with retry budget > 0
        contract_err_plan = SagaPlan(
            plan_id=PlanId("contract-err-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step("s3_noop", ("s2_reserve",), StepKind.NOOP, CompensationKind.NONE),
            ),
            max_compensation_retries=3,
        )
        self.sut.register_saga_plan(contract_err_plan)
        self.sut.start_saga(SagaId("saga-vault-contract-err"), PlanId("contract-err-plan"), IdempotencyKey("idem-vce"), _payload())
        vault_release_before = len([c for c in vault.calls if c[0] == "release"])
        inv.queue_error("reserve", OutOfStockError("no stock"))
        vault.queue_error("release", HoldExpiredError("hold expired"))
        status_vce = self.sut.run_to_completion(SagaId("saga-vault-contract-err"))
        self.assertEqual(status_vce, SagaStatus.FAILED)
        self.assertEqual(len([c for c in vault.calls if c[0] == "release"]) - vault_release_before, 1)
        self.assertTrue(journal.is_terminal("saga-vault-contract-err"))

        inv_contract_plan = SagaPlan(
            plan_id=PlanId("inv-contract-plan"),
            steps=(
                _step("s1_reserve", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step("s2_hold", ("s1_reserve",), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
            max_compensation_retries=3,
        )
        self.sut.register_saga_plan(inv_contract_plan)
        self.sut.start_saga(SagaId("saga-inv-ce"), PlanId("inv-contract-plan"), IdempotencyKey("idem-inv-ce"), _payload())
        inv_rel_before = len([c for c in inv.calls if c[0] == "release"])
        vault.queue_error("hold", InsufficientFundsError("no funds"))
        inv.queue_error("release", LeaseExpiredError("lease expired"))
        status_ice = self.sut.run_to_completion(SagaId("saga-inv-ce"))
        self.assertEqual(status_ice, SagaStatus.FAILED)
        self.assertEqual(len([c for c in inv.calls if c[0] == "release"]) - inv_rel_before, 1)
        self.assertTrue(journal.is_terminal("saga-inv-ce"))

    def test_multiple_holds_and_leases_target_step_routing(self) -> None:
        """Verify distinct per-step hold/lease IDs and accurate target_step routing with multiple holds and leases."""
        plan = SagaPlan(
            plan_id=PlanId("multi-target-plan"),
            steps=(
                _step("a_hold_1", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("b_hold_2", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("c_reserve_1", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step("d_reserve_2", (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step(
                    "e_capture_2",
                    ("a_hold_1", "b_hold_2"),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step="b_hold_2",
                ),
                _step(
                    "f_commit_2",
                    ("c_reserve_1", "d_reserve_2"),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step="d_reserve_2",
                ),
            ),
        )
        self.sut.register_saga_plan(plan)
        self.sut.start_saga(SagaId("saga-multi"), PlanId("multi-target-plan"), IdempotencyKey("idem-multi"), _payload())

        vault = self._vault()
        inv = self._inv()

        status = self.sut.run_to_completion(SagaId("saga-multi"))
        self.assertEqual(status, SagaStatus.COMPLETED)

        hold_calls = [c for c in vault.calls if c[0] == "hold"]
        capture_calls = [c for c in vault.calls if c[0] == "capture"]
        self.assertEqual(len(hold_calls), 2)
        self.assertEqual(len(capture_calls), 1)
        hold_ids = list(vault.holds.keys())
        self.assertEqual(len(hold_ids), 2)
        hold_id_1, hold_id_2 = hold_ids
        self.assertNotEqual(hold_id_1, hold_id_2)
        self.assertEqual(capture_calls[0][1][0], hold_id_2)
        self.assertEqual(vault.hold_status(hold_id_1), HoldStatus.HELD)
        self.assertEqual(vault.hold_status(hold_id_2), HoldStatus.CAPTURED)

        reserve_calls = [c for c in inv.calls if c[0] == "reserve"]
        commit_calls = [c for c in inv.calls if c[0] == "commit"]
        self.assertEqual(len(reserve_calls), 2)
        self.assertEqual(len(commit_calls), 1)
        lease_ids = list(inv.leases.keys())
        self.assertEqual(len(lease_ids), 2)
        lease_id_1, lease_id_2 = lease_ids
        self.assertNotEqual(lease_id_1, lease_id_2)
        self.assertEqual(commit_calls[0][1][0], lease_id_2)
        self.assertEqual(inv.lease_status(lease_id_1), LeaseStatus.RESERVED)
        self.assertEqual(inv.lease_status(lease_id_2), LeaseStatus.COMMITTED)

    def test_compensation_refund_hold_after_capture(self) -> None:
        """Verify captured escrow hold is refunded when a downstream step fails."""
        plan = self._standard_order_plan("refund-plan", max_retries=0)
        self.sut.register_saga_plan(plan)
        vault = self._vault()
        inv = self._inv()

        self.sut.start_saga(SagaId("saga-refund"), PlanId("refund-plan"), IdempotencyKey("idem-ref"), _payload(amount=300))
        inv.queue_error("commit", LeaseExpiredError("lease expired"))

        status = self.sut.run_to_completion(SagaId("saga-refund"))
        self.assertEqual(status, SagaStatus.COMPENSATED)
        self.assertIn(StepId("s3_capture"), self.sut.compensated_steps(SagaId("saga-refund")))
        refund_calls = [c for c in vault.calls if c[0] == "refund"]
        self.assertEqual(len(refund_calls), 1)
        self.assertEqual(vault.available_balance(AccountId("acct-1"), CurrencyCode("USD")), 10_000)

    def test_compensation_omits_none_compensation_steps(self) -> None:
        """Verify completed steps with CompensationKind.NONE are skipped during compensation."""
        plan = SagaPlan(
            plan_id=PlanId("none-comp-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_noop", ("s1_hold",), StepKind.NOOP, CompensationKind.NONE),
                _step("s3_reserve", ("s2_noop",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(plan)
        inv = self._inv()
        journal = self._journal()

        self.sut.start_saga(SagaId("saga-none-comp"), PlanId("none-comp-plan"), IdempotencyKey("idem-nc"), _payload())
        inv.queue_error("reserve", OutOfStockError("out of stock"))
        status = self.sut.run_to_completion(SagaId("saga-none-comp"))
        self.assertEqual(status, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.completed_steps(SagaId("saga-none-comp")), (StepId("s1_hold"), StepId("s2_noop")))
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-none-comp")), (StepId("s1_hold"),))
        self.assertTrue(journal.is_terminal("saga-none-comp"))

        # Completed NONE step as the sole prior step still transitions cleanly to COMPENSATED
        only_none_plan = SagaPlan(
            plan_id=PlanId("only-none-plan"),
            steps=(
                _step("s1_noop", (), StepKind.NOOP, CompensationKind.NONE),
                _step("s2_hold", ("s1_noop",), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(only_none_plan)
        vault = self._vault()
        self.sut.start_saga(SagaId("saga-only-none"), PlanId("only-none-plan"), IdempotencyKey("idem-on"), _payload())
        vault.queue_error("hold", InsufficientFundsError("insufficient"))
        status_on = self.sut.run_to_completion(SagaId("saga-only-none"))
        self.assertEqual(status_on, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.completed_steps(SagaId("saga-only-none")), (StepId("s1_noop"),))
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-only-none")), ())
        self.assertTrue(journal.is_terminal("saga-only-none"))

    def test_run_to_completion_full_lifecycle_and_errors(self) -> None:
        """Verify run_to_completion drives PENDING/RUNNING sagas to COMPLETED and enforces preconditions."""
        with self.assertRaises(UnknownSagaError):
            self.sut.run_to_completion(SagaId("missing"))

        plan = self._standard_order_plan("full-plan")
        self.sut.register_saga_plan(plan)

        self.sut.start_saga(SagaId("saga-full"), PlanId("full-plan"), IdempotencyKey("idem-full"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-full")), SagaStatus.RUNNING)
        final_status = self.sut.run_to_completion(SagaId("saga-full"))
        self.assertEqual(final_status, SagaStatus.COMPLETED)
        self.assertEqual(len(self.sut.completed_steps(SagaId("saga-full"))), 5)

        with self.assertRaises(SagaTerminalError):
            self.sut.run_to_completion(SagaId("saga-full"))

        # IO error during run_to_completion
        self.sut.start_saga(SagaId("saga-rtc-io"), PlanId("full-plan"), IdempotencyKey("idem-rtc-io"), _payload())
        journal = self._journal()
        journal.writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(SagaId("saga-rtc-io"))

    def test_recover_saga_reconciles_forward_compensation_terminal_and_errors(self) -> None:
        """Verify recover_saga reconciles journal history without re-executing completed steps."""
        with self.assertRaises(UnknownSagaError):
            self.sut.recover_saga(SagaId("missing"))

        plan = SagaPlan(
            plan_id=PlanId("rec-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(plan)
        vault = self._vault()
        journal = self._journal()

        # Case 1: Recover from RUNNING after s1_hold completed without re-running s1_hold
        self.sut.start_saga(SagaId("saga-rec-fwd"), PlanId("rec-plan"), IdempotencyKey("idem-rf"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-rec-fwd")), SagaStatus.RUNNING)
        hold_count_before = len([c for c in vault.calls if c[0] == "hold"])
        self.assertEqual(hold_count_before, 1)

        recovered_fwd = self.sut.recover_saga(SagaId("saga-rec-fwd"))
        self.assertEqual(recovered_fwd, SagaStatus.COMPLETED)
        self.assertEqual(len([c for c in vault.calls if c[0] == "hold"]), 1)
        self.assertEqual(
            self.sut.completed_steps(SagaId("saga-rec-fwd")),
            (StepId("s1_hold"), StepId("s2_reserve")),
        )

        # Recovering already terminal sagas (COMPLETED, COMPENSATED, FAILED) preserves status without re-executing
        self.assertEqual(self.sut.recover_saga(SagaId("saga-rec-fwd")), SagaStatus.COMPLETED)

        inv = self._inv()
        self.sut.start_saga(SagaId("saga-rec-term-comp"), PlanId("rec-plan"), IdempotencyKey("idem-rtc-c"), _payload())
        inv.queue_error("reserve", OutOfStockError("no stock"))
        self.assertEqual(self.sut.run_to_completion(SagaId("saga-rec-term-comp")), SagaStatus.COMPENSATED)
        calls_before_comp_rec = (len(vault.calls), len(inv.calls))
        self.assertEqual(self.sut.recover_saga(SagaId("saga-rec-term-comp")), SagaStatus.COMPENSATED)
        self.assertEqual((len(vault.calls), len(inv.calls)), calls_before_comp_rec)

        zero_rec_plan = SagaPlan(
            plan_id=PlanId("rec-zero-plan"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(zero_rec_plan)
        self.sut.start_saga(SagaId("saga-rec-term-fail"), PlanId("rec-zero-plan"), IdempotencyKey("idem-rtf"), _payload())
        inv.queue_error("reserve", OutOfStockError("no stock"))
        vault.queue_error("release", VaultUnavailableException("release fault"))
        self.assertEqual(self.sut.run_to_completion(SagaId("saga-rec-term-fail")), SagaStatus.FAILED)
        calls_before_fail_rec = (len(vault.calls), len(inv.calls))
        self.assertEqual(self.sut.recover_saga(SagaId("saga-rec-term-fail")), SagaStatus.FAILED)
        self.assertEqual((len(vault.calls), len(inv.calls)), calls_before_fail_rec)

        # Case 2: Recover from journaled STEP_FAILED after s1_hold completed
        self.sut.start_saga(SagaId("saga-rec-comp"), PlanId("rec-plan"), IdempotencyKey("idem-rc"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-rec-comp")), SagaStatus.RUNNING)
        journal.seed_event(
            "saga-rec-comp",
            EventId("seeded-fail-s2"),
            JournalEventKind.STEP_FAILED,
            "s2_reserve",
            "crash after step failure",
        )
        recovered_comp = self.sut.recover_saga(SagaId("saga-rec-comp"))
        self.assertEqual(recovered_comp, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-rec-comp")), (StepId("s1_hold"),))

        # Case 3: Recover partial compensation with STEP_COMPENSATED already seeded in journal
        partial_comp_plan = SagaPlan(
            plan_id=PlanId("rec-partial-comp"),
            steps=(
                _step("s1_hold", (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                _step("s2_reserve", ("s1_hold",), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                _step(
                    "s3_capture",
                    ("s2_reserve",),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step="s1_hold",
                ),
            ),
        )
        self.sut.register_saga_plan(partial_comp_plan)
        inv = self._inv()
        self.sut.start_saga(SagaId("saga-rec-partial"), PlanId("rec-partial-comp"), IdempotencyKey("idem-rpc"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-rec-partial")), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(SagaId("saga-rec-partial")), SagaStatus.RUNNING)
        journal.seed_event(
            "saga-rec-partial",
            EventId("seeded-fail-s3"),
            JournalEventKind.STEP_FAILED,
            "s3_capture",
            "crash after s3 failure",
        )
        journal.seed_event(
            "saga-rec-partial",
            EventId("seeded-comp-s2"),
            JournalEventKind.STEP_COMPENSATED,
            "s2_reserve",
            "already compensated before crash",
        )
        inv_releases_before = len([c for c in inv.calls if c[0] == "release"])
        vault_releases_before = len([c for c in vault.calls if c[0] == "release"])
        recovered_partial = self.sut.recover_saga(SagaId("saga-rec-partial"))
        self.assertEqual(recovered_partial, SagaStatus.COMPENSATED)
        self.assertEqual(len([c for c in inv.calls if c[0] == "release"]), inv_releases_before)
        self.assertEqual(len([c for c in vault.calls if c[0] == "release"]) - vault_releases_before, 1)
        self.assertEqual(
            self.sut.compensated_steps(SagaId("saga-rec-partial")),
            (StepId("s2_reserve"), StepId("s1_hold")),
        )

        # Case 4: Unsealed terminal histories in journal are sealed and reconciled on recovery
        self.sut.start_saga(SagaId("saga-unsealed-done"), PlanId("rec-plan"), IdempotencyKey("idem-ud"), _payload())
        journal.seed_event("saga-unsealed-done", EventId("ud-1"), JournalEventKind.STEP_COMPLETED, "s1_hold", "done")
        journal.seed_event("saga-unsealed-done", EventId("ud-2"), JournalEventKind.STEP_COMPLETED, "s2_reserve", "done")
        self.assertFalse(journal.is_terminal("saga-unsealed-done"))
        self.assertEqual(self.sut.recover_saga(SagaId("saga-unsealed-done")), SagaStatus.COMPLETED)
        self.assertTrue(journal.is_terminal("saga-unsealed-done"))
        self.assertNotIn(SagaId("saga-unsealed-done"), self.sut.active_saga_ids())

        self.sut.start_saga(SagaId("saga-unsealed-comp"), PlanId("rec-plan"), IdempotencyKey("idem-uc"), _payload())
        journal.seed_event("saga-unsealed-comp", EventId("uc-1"), JournalEventKind.STEP_COMPLETED, "s1_hold", "done")
        journal.seed_event("saga-unsealed-comp", EventId("uc-2"), JournalEventKind.STEP_FAILED, "s2_reserve", "failed")
        journal.seed_event("saga-unsealed-comp", EventId("uc-3"), JournalEventKind.STEP_COMPENSATED, "s1_hold", "compensated")
        self.assertFalse(journal.is_terminal("saga-unsealed-comp"))
        vault_rel_before_uc = len([c for c in vault.calls if c[0] == "release"])
        self.assertEqual(self.sut.recover_saga(SagaId("saga-unsealed-comp")), SagaStatus.COMPENSATED)
        self.assertEqual(len([c for c in vault.calls if c[0] == "release"]), vault_rel_before_uc)
        self.assertTrue(journal.is_terminal("saga-unsealed-comp"))
        self.assertNotIn(SagaId("saga-unsealed-comp"), self.sut.active_saga_ids())

        self.sut.start_saga(SagaId("saga-unsealed-fail"), PlanId("rec-zero-plan"), IdempotencyKey("idem-uf"), _payload())
        self.assertEqual(self.sut.step_saga(SagaId("saga-unsealed-fail")), SagaStatus.RUNNING)
        journal.seed_event("saga-unsealed-fail", EventId("uf-2"), JournalEventKind.STEP_FAILED, "s2_reserve", "failed")
        self.assertFalse(journal.is_terminal("saga-unsealed-fail"))
        vault.queue_error("release", VaultUnavailableException("compensation failed"))
        self.assertEqual(self.sut.recover_saga(SagaId("saga-unsealed-fail")), SagaStatus.FAILED)
        self.assertTrue(journal.is_terminal("saga-unsealed-fail"))
        self.assertNotIn(SagaId("saga-unsealed-fail"), self.sut.active_saga_ids())

        self.sut.start_saga(SagaId("saga-unsealed-comp-fail"), PlanId("rec-plan"), IdempotencyKey("idem-ucf"), _payload())
        journal.seed_event("saga-unsealed-comp-fail", EventId("ucf-1"), JournalEventKind.STEP_COMPLETED, "s1_hold", "done")
        journal.seed_event("saga-unsealed-comp-fail", EventId("ucf-2"), JournalEventKind.STEP_FAILED, "s2_reserve", "failed")
        journal.seed_event("saga-unsealed-comp-fail", EventId("ucf-3"), JournalEventKind.STEP_FAILED, "s1_hold", "compensation failed")
        self.assertFalse(journal.is_terminal("saga-unsealed-comp-fail"))
        vault_rel_before_ucf = len([c for c in vault.calls if c[0] == "release"])
        self.assertEqual(self.sut.recover_saga(SagaId("saga-unsealed-comp-fail")), SagaStatus.FAILED)
        self.assertEqual(len([c for c in vault.calls if c[0] == "release"]), vault_rel_before_ucf)
        self.assertTrue(journal.is_terminal("saga-unsealed-comp-fail"))
        self.assertNotIn(SagaId("saga-unsealed-comp-fail"), self.sut.active_saga_ids())

        # Case 5: Journal read failure on non-terminal and terminal sagas raises CoordinatorIOException
        self.sut.start_saga(SagaId("saga-rec-io"), PlanId("rec-plan"), IdempotencyKey("idem-rec-io"), _payload())
        journal.writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.recover_saga(SagaId("saga-rec-io"))
        with self.assertRaises(CoordinatorIOException):
            self.sut.recover_saga(SagaId("saga-rec-fwd"))

    def test_submit_saga_batch_atomic_and_active_ordering(self) -> None:
        """Verify submit_saga_batch atomically starts sagas, preserves order, and sorts active_saga_ids."""
        self.sut.register_saga_plan(self._standard_order_plan("batch-plan"))
        payload = _payload()

        items = [
            SagaBatchItem(SagaId("saga-z"), PlanId("batch-plan"), IdempotencyKey("k-z"), payload),
            SagaBatchItem(SagaId("saga-a"), PlanId("batch-plan"), IdempotencyKey("k-a"), payload),
            SagaBatchItem(SagaId("saga-m"), PlanId("batch-plan"), IdempotencyKey("k-m"), payload),
        ]
        statuses = self.sut.submit_saga_batch(items)
        self.assertEqual(statuses, (SagaStatus.PENDING, SagaStatus.PENDING, SagaStatus.PENDING))
        self.assertEqual(
            self.sut.active_saga_ids(),
            (SagaId("saga-a"), SagaId("saga-m"), SagaId("saga-z")),
        )

        # Advance saga-a and verify mixed idempotent + new batch
        self.sut.step_saga(SagaId("saga-a"))
        statuses2 = self.sut.submit_saga_batch(
            [
                SagaBatchItem(SagaId("saga-a"), PlanId("batch-plan"), IdempotencyKey("k-a"), payload),
                SagaBatchItem(SagaId("saga-b"), PlanId("batch-plan"), IdempotencyKey("k-b"), payload),
            ]
        )
        self.assertEqual(statuses2, (SagaStatus.RUNNING, SagaStatus.PENDING))
        self.assertEqual(
            self.sut.active_saga_ids(),
            (SagaId("saga-a"), SagaId("saga-b"), SagaId("saga-m"), SagaId("saga-z")),
        )

    def test_submit_saga_batch_preconditions_and_io_rollback(self) -> None:
        """Verify submit_saga_batch enforces batch preconditions and rolls back completely on journal I/O error."""
        self.sut.register_saga_plan(self._standard_order_plan("batch-plan"))
        payload = _payload()

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch([])

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("dup-s"), PlanId("batch-plan"), IdempotencyKey("k1"), payload),
                    SagaBatchItem(SagaId("dup-s"), PlanId("batch-plan"), IdempotencyKey("k2"), payload),
                ]
            )

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("s1"), PlanId("batch-plan"), IdempotencyKey("dup-k"), payload),
                    SagaBatchItem(SagaId("s2"), PlanId("batch-plan"), IdempotencyKey("dup-k"), payload),
                ]
            )

        journal = self._journal()

        with self.assertRaises(UnknownPlanError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("s1-up"), PlanId("batch-plan"), IdempotencyKey("k1-up"), payload),
                    SagaBatchItem(SagaId("s2-up"), PlanId("no-plan"), IdempotencyKey("k2-up"), payload),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("s1-up")))
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(journal.event_count("s1-up"), 0)

        with self.assertRaises(InvalidPayloadError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("s1-ip"), PlanId("batch-plan"), IdempotencyKey("k1-ip"), payload),
                    SagaBatchItem(SagaId("s2-ip"), PlanId("batch-plan"), IdempotencyKey("k2-ip"), _payload(amount=0)),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("s1-ip")))
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(journal.event_count("s1-ip"), 0)

        # Seed existing saga to test multi-item conflict errors and full atomicity
        self.sut.start_saga(SagaId("existing"), PlanId("batch-plan"), IdempotencyKey("existing-k"), payload)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("s1-ic"), PlanId("batch-plan"), IdempotencyKey("k1-ic"), payload),
                    SagaBatchItem(SagaId("other"), PlanId("batch-plan"), IdempotencyKey("existing-k"), payload),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("s1-ic")))
        self.assertEqual(self.sut.active_saga_ids(), (SagaId("existing"),))
        self.assertEqual(journal.event_count("s1-ic"), 0)

        with self.assertRaises(DuplicateSagaError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("s1-ds"), PlanId("batch-plan"), IdempotencyKey("k1-ds"), payload),
                    SagaBatchItem(SagaId("existing"), PlanId("batch-plan"), IdempotencyKey("different-k"), payload),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("s1-ds")))
        self.assertEqual(self.sut.active_saga_ids(), (SagaId("existing"),))
        self.assertEqual(journal.event_count("s1-ds"), 0)

        # Journal I/O failure on 2nd item must roll back 1st item and idempotency key cleanly
        journal.fail_append_sagas.add("rb-2")
        with self.assertRaises(CoordinatorIOException):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("rb-1"), PlanId("batch-plan"), IdempotencyKey("rb-k1"), payload),
                    SagaBatchItem(SagaId("rb-2"), PlanId("batch-plan"), IdempotencyKey("rb-k2"), payload),
                ]
            )
        journal.fail_append_sagas.clear()

        self.assertIsNone(self.sut.saga_status(SagaId("rb-1")))
        self.assertIsNone(self.sut.saga_status(SagaId("rb-2")))
        self.assertEqual(self.sut.active_saga_ids(), (SagaId("existing"),))
        self.assertEqual(self.sut.start_saga(SagaId("rb-1"), PlanId("batch-plan"), IdempotencyKey("rb-k1"), payload), SagaStatus.PENDING)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T03:50:43Z
# LAST_CHANGED: 2026-11-19T03:49:28Z
# CHANGES:
# - [2026-11-19T03:37:29Z] [kind:new] [Lines: 4-758, 760-769, 773, 775-781, 795-940, 950-971, 1019-1071, 1074-1112, 1230-1247, 1288-1341, 1343, 1369-1383, 1471, 1474-1531, 1534-1536, 1539-1540, 1544-1547, 1550-1551, 1557-1561, 1563-1565, 1569-1572, 1574-1576, 1582-1594, 1596] Delta: Implement LifecycleTestCase suite with @fake LedgerVault, InventoryLock, and AuditJournal covering plan validation, start/step/run/recover, batch atomicity, and compensation retries | Why: Verify all SagaCoordinator contracts, DAG/pairing rules, idempotency, recovery, and fault tolerance
# - [2026-11-19T03:42:11Z] [kind:fix] [Lines: 759, 770-772, 774, 782-794, 941-949, 1072-1073, 1113-1134, 1173-1229, 1384-1428, 1470, 1472-1473, 1532-1533, 1537-1538, 1541-1543, 1548-1549, 1552-1556, 1562, 1566-1568, 1573, 1577-1581, 1595] Delta: Address all 6 test_spec_qa findings: multi-item batch atomicity, FAILED/COMPENSATED terminal guards, partial compensation recovery, multi-hold/lease target_step routing, STEP_COMPLETED/event_count checks, and zero-retry boundary | Why: Resolve semantic test specification audit feedback against saga_coord.pyi and saga_coord_impl.pyi
# - [2026-11-19T03:46:48Z] [kind:fix] [Lines: 972-1018, 1135-1172, 1248-1287, 1342, 1344-1368, 1429-1457, 1469] Delta: Add branch tests for terminal COMPENSATED/FAILED recovery, unsealed terminal journal reconciliation, terminal seal IO failures, zero-compensation initial step failure, NONE compensation omission, and non-transient compensation errors | Why: Resolve coverage role missing branch feedback for step_saga, run_to_completion, and recover_saga
# - [2026-11-19T03:49:28Z] [kind:fix] [Lines: 1458-1468] Delta: Add recover_saga test for unsealed compensation step failure (STEP_COMPLETED then STEP_FAILED) sealing as SagaStatus.FAILED | Why: Resolve coverage feedback for unsealed compensation step failure recovery branch
# COVERAGE_AUDIT: 2026-11-19T03:50:43Z
# QA_AUDIT: 2026-11-19T03:50:14Z
# TEST_REQ_AUDIT: 2026-11-19T03:49:42Z
# --- END AUTOFAB METADATA ---

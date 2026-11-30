from __future__ import annotations

import unittest
from typing import Dict, List, Optional, Tuple

from saga_coord_gemini_flash_2.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
    TerminalSagaError,
)
from saga_coord_gemini_flash_2.parts.saga_coord.lib.inventory_lock import (
    DuplicateLeaseError,
    InvalidLeaseStateError,
    InvalidQuantityError,
    InventoryLock,
    LeaseExpiredError,
    LeaseId,
    LeaseRecord,
    LeaseStatus,
    LockTimeoutException,
    OutOfStockError,
    SkuId,
    UnknownLeaseError,
)
from saga_coord_gemini_flash_2.parts.saga_coord.lib.ledger_vault import (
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
from saga_coord_gemini_flash_2.parts.saga_coord.lib.saga_coord import (
    CompensationKind,
    CoordinatorIOException,
    DuplicatePlanError,
    DuplicateSagaError,
    IdempotencyConflictError,
    IdempotencyKey,
    InvalidBatchError,
    InvalidPayloadError,
    InvalidPlanError,
    InvalidSagaStateError,
    PivotReachedError,
    PlanId,
    QuotaExceededError,
    SagaBatchItem,
    SagaId,
    SagaPlan,
    SagaPayload,
    SagaQueuedError,
    SagaStatus,
    SagaStepDef,
    SagaTerminalError,
    StepId,
    StepKind,
    StepResourceOverride,
    StepRole,
    UnknownPlanError,
    UnknownSagaError,
)
from saga_coord_gemini_flash_2.parts.saga_coord.lib import saga_coord_impl
from support.lib.lifecycle import LifecycleTestCase, fake, system


def make_saga_id(value: str) -> SagaId:
    """Wrap raw string as SagaId."""
    return SagaId(value)


def make_plan_id(value: str) -> PlanId:
    """Wrap raw string as PlanId."""
    return PlanId(value)


def make_step_id(value: str) -> StepId:
    """Wrap raw string as StepId."""
    return StepId(value)


def make_idem_key(value: str) -> IdempotencyKey:
    """Wrap raw string as IdempotencyKey."""
    return IdempotencyKey(value)


def make_account_id(value: str) -> AccountId:
    """Wrap raw string as AccountId."""
    return AccountId(value)


def make_currency(value: str) -> CurrencyCode:
    """Wrap raw string as CurrencyCode."""
    return CurrencyCode(value)


def make_sku(value: str) -> SkuId:
    """Wrap raw string as SkuId."""
    return SkuId(value)


def make_payload(
    account_id: str = "acct-1",
    currency: str = "USD",
    amount: int = 100,
    sku: str = "sku-1",
    quantity: int = 2,
    ttl_ticks: int = 5,
    step_overrides: Tuple[StepResourceOverride, ...] = (),
) -> SagaPayload:
    """Build a valid default SagaPayload with optional overrides."""
    return SagaPayload(
        account_id=account_id,
        currency=currency,
        amount=amount,
        sku=sku,
        quantity=quantity,
        ttl_ticks=ttl_ticks,
        step_overrides=step_overrides,
    )


def make_simple_plan(plan_id: str = "plan-simple", retries: int = 1) -> SagaPlan:
    """Build a valid two-step pre-pivot plan."""
    s1 = make_step_id("s1")
    s2 = make_step_id("s2")
    return SagaPlan(
        plan_id=make_plan_id(plan_id),
        steps=(
            SagaStepDef(
                step_id=s1,
                depends_on=(),
                action=StepKind.HOLD_FUNDS,
                compensation=CompensationKind.RELEASE_HOLD,
            ),
            SagaStepDef(
                step_id=s2,
                depends_on=(s1,),
                action=StepKind.RESERVE_STOCK,
                compensation=CompensationKind.RELEASE_STOCK,
            ),
        ),
        max_compensation_retries=retries,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit tests for SagaCoordinatorImpl against contract specifications."""

    target = saga_coord_impl

    @fake(LedgerVault, tier=system)
    class FakeLedgerVault:
        """In-memory fake LedgerVault with configurable balances and fault injection."""

        def __init__(self) -> None:
            self.default_balance: int = 100_000
            self.balances: Dict[Tuple[AccountId, CurrencyCode], int] = {}
            self.holds: Dict[HoldId, HoldRecord] = {}
            self.available: bool = True
            self.fail_hold_count: int = 0
            self.fail_capture_count: int = 0
            self.fail_release_count: int = 0
            self.fail_refund_count: int = 0
            self.calls: List[Tuple[str, ...]] = []

        def set_balance(self, account_id: AccountId, currency: CurrencyCode, amount: int) -> None:
            self.balances[(account_id, currency)] = amount

        def hold(
            self,
            hold_id: HoldId,
            account_id: AccountId,
            currency: CurrencyCode,
            amount: int,
        ) -> HoldRecord:
            self.calls.append(("hold", str(hold_id), str(account_id), str(currency), str(amount)))
            if self.fail_hold_count > 0:
                self.fail_hold_count -= 1
                raise VaultUnavailableException("vault unavailable")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            if amount <= 0:
                raise InvalidAmountError("amount must be positive")
            if hold_id in self.holds:
                raise DuplicateHoldError("duplicate hold")
            avail = self.available_balance(account_id, currency)
            if avail < amount:
                raise InsufficientFundsError("insufficient funds")
            self.balances[(account_id, currency)] = avail - amount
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
            self.calls.append(("capture", str(hold_id)))
            if self.fail_capture_count > 0:
                self.fail_capture_count -= 1
                raise VaultUnavailableException("vault unavailable")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            if hold_id not in self.holds:
                raise UnknownHoldError("unknown hold")
            existing = self.holds[hold_id]
            if existing.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if existing.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            updated = HoldRecord(
                hold_id=existing.hold_id,
                account_id=existing.account_id,
                currency=existing.currency,
                amount=existing.amount,
                status=HoldStatus.CAPTURED,
            )
            self.holds[hold_id] = updated
            return updated

        def release(self, hold_id: HoldId) -> HoldRecord:
            self.calls.append(("release", str(hold_id)))
            if self.fail_release_count > 0:
                self.fail_release_count -= 1
                raise VaultUnavailableException("vault unavailable")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            if hold_id not in self.holds:
                raise UnknownHoldError("unknown hold")
            existing = self.holds[hold_id]
            if existing.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if existing.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            avail = self.available_balance(existing.account_id, existing.currency)
            self.balances[(existing.account_id, existing.currency)] = avail + existing.amount
            updated = HoldRecord(
                hold_id=existing.hold_id,
                account_id=existing.account_id,
                currency=existing.currency,
                amount=existing.amount,
                status=HoldStatus.RELEASED,
            )
            self.holds[hold_id] = updated
            return updated

        def refund(self, hold_id: HoldId) -> HoldRecord:
            self.calls.append(("refund", str(hold_id)))
            if self.fail_refund_count > 0:
                self.fail_refund_count -= 1
                raise VaultUnavailableException("vault unavailable")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            if hold_id not in self.holds:
                raise UnknownHoldError("unknown hold")
            existing = self.holds[hold_id]
            if existing.status != HoldStatus.CAPTURED:
                raise InvalidHoldStateError("hold not captured")
            avail = self.available_balance(existing.account_id, existing.currency)
            self.balances[(existing.account_id, existing.currency)] = avail + existing.amount
            updated = HoldRecord(
                hold_id=existing.hold_id,
                account_id=existing.account_id,
                currency=existing.currency,
                amount=existing.amount,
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
            return None if rec is None else rec.status

        def held_amount(self, hold_id: HoldId) -> int:
            rec = self.holds.get(hold_id)
            return 0 if rec is None else rec.amount

        def is_available(self) -> bool:
            return self.available

        def total_holds(self) -> int:
            return len(self.holds)

    @fake(InventoryLock, tier=system)
    class FakeInventoryLock:
        """In-memory fake InventoryLock with configurable stock and fault injection."""

        def __init__(self) -> None:
            self.default_stock: int = 10_000
            self.stock: Dict[SkuId, int] = {}
            self.leases: Dict[LeaseId, LeaseRecord] = {}
            self.healthy: bool = True
            self.fail_reserve_count: int = 0
            self.fail_commit_count: int = 0
            self.fail_release_count: int = 0
            self.fail_extend_count: int = 0
            self.calls: List[Tuple[str, ...]] = []

        def set_stock(self, sku: SkuId, quantity: int) -> None:
            self.stock[sku] = quantity

        def expire_lease(self, lease_id: LeaseId) -> None:
            existing = self.leases[lease_id]
            self.leases[lease_id] = LeaseRecord(
                lease_id=existing.lease_id,
                sku=existing.sku,
                quantity=existing.quantity,
                ttl_ticks=0,
                status=LeaseStatus.EXPIRED,
            )

        def reserve(
            self,
            lease_id: LeaseId,
            sku: SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> LeaseRecord:
            self.calls.append(("reserve", str(lease_id), str(sku), str(quantity), str(ttl_ticks)))
            if self.fail_reserve_count > 0:
                self.fail_reserve_count -= 1
                raise LockTimeoutException("lock timeout")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            if quantity <= 0 or ttl_ticks <= 0:
                raise InvalidQuantityError("quantity and ttl must be positive")
            if lease_id in self.leases:
                raise DuplicateLeaseError("duplicate lease")
            avail = self.available_stock(sku)
            if avail < quantity:
                raise OutOfStockError("out of stock")
            self.stock[sku] = avail - quantity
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
            self.calls.append(("commit", str(lease_id)))
            if self.fail_commit_count > 0:
                self.fail_commit_count -= 1
                raise LockTimeoutException("lock timeout")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            if lease_id not in self.leases:
                raise UnknownLeaseError("unknown lease")
            existing = self.leases[lease_id]
            if existing.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if existing.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            updated = LeaseRecord(
                lease_id=existing.lease_id,
                sku=existing.sku,
                quantity=existing.quantity,
                ttl_ticks=existing.ttl_ticks,
                status=LeaseStatus.COMMITTED,
            )
            self.leases[lease_id] = updated
            return updated

        def release(self, lease_id: LeaseId) -> LeaseRecord:
            self.calls.append(("release", str(lease_id)))
            if self.fail_release_count > 0:
                self.fail_release_count -= 1
                raise LockTimeoutException("lock timeout")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            if lease_id not in self.leases:
                raise UnknownLeaseError("unknown lease")
            existing = self.leases[lease_id]
            if existing.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if existing.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            avail = self.available_stock(existing.sku)
            self.stock[existing.sku] = avail + existing.quantity
            updated = LeaseRecord(
                lease_id=existing.lease_id,
                sku=existing.sku,
                quantity=existing.quantity,
                ttl_ticks=existing.ttl_ticks,
                status=LeaseStatus.RELEASED,
            )
            self.leases[lease_id] = updated
            return updated

        def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
            self.calls.append(("extend_lease", str(lease_id), str(extra_ticks)))
            if self.fail_extend_count > 0:
                self.fail_extend_count -= 1
                raise LockTimeoutException("lock timeout")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            if extra_ticks <= 0:
                raise InvalidQuantityError("extra_ticks must be positive")
            if lease_id not in self.leases:
                raise UnknownLeaseError("unknown lease")
            existing = self.leases[lease_id]
            if existing.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if existing.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            updated = LeaseRecord(
                lease_id=existing.lease_id,
                sku=existing.sku,
                quantity=existing.quantity,
                ttl_ticks=existing.ttl_ticks + extra_ticks,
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
            return None if rec is None else rec.status

        def lease_quantity(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(lease_id)
            return 0 if rec is None else rec.quantity

        def lease_ttl(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(lease_id)
            return 0 if rec is None else rec.ttl_ticks

        def is_healthy(self) -> bool:
            return self.healthy

    @fake(AuditJournal, tier=system)
    class FakeAuditJournal:
        """In-memory fake AuditJournal enforcing append-only terminal semantics and I/O faults."""

        def __init__(self) -> None:
            self.streams: Dict[str, List[JournalEvent]] = {}
            self.history: List[JournalEvent] = []
            self.terminal_streams: set[str] = set()
            self.writable: bool = True
            self.fail_append_after: Optional[int] = None
            self.fail_mark_terminal_count: int = 0
            self.fail_read_count: int = 0
            self.total_appends: int = 0

        def append_event(
            self,
            saga_id: str,
            event_id: EventId,
            kind: JournalEventKind,
            step_id: str,
            detail: str,
        ) -> JournalEvent:
            if not self.writable:
                raise JournalIOException("journal not writable")
            if self.fail_append_after is not None and self.total_appends >= self.fail_append_after:
                raise JournalIOException("injected append failure")
            events = self.streams.get(saga_id, [])
            for existing in events:
                if existing.event_id == event_id:
                    return existing
            if saga_id in self.terminal_streams:
                raise TerminalSagaError("saga stream already terminal")
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(events) + 1,
                kind=kind,
                step_id=step_id,
                detail=detail,
            )
            if saga_id not in self.streams:
                self.streams[saga_id] = []
            self.streams[saga_id].append(event)
            self.history.append(event)
            self.total_appends += 1
            return event

        def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
            if self.fail_read_count > 0:
                self.fail_read_count -= 1
                raise JournalIOException("injected read failure")
            if not self.writable:
                raise JournalIOException("journal not writable")
            return tuple(self.streams.get(saga_id, []))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: EventId,
            detail: str,
        ) -> JournalEvent:
            if self.fail_mark_terminal_count > 0:
                self.fail_mark_terminal_count -= 1
                raise JournalIOException("injected mark_terminal failure")
            if not self.writable:
                raise JournalIOException("journal not writable")
            events = self.streams.get(saga_id, [])
            for existing in events:
                if existing.event_id == event_id:
                    return existing
            if saga_id in self.terminal_streams:
                raise TerminalSagaError("saga stream already terminal")
            event = JournalEvent(
                event_id=event_id,
                saga_id=saga_id,
                seq=len(events) + 1,
                kind=JournalEventKind.SAGA_TERMINATED,
                step_id="",
                detail=detail,
            )
            if saga_id not in self.streams:
                self.streams[saga_id] = []
            self.streams[saga_id].append(event)
            self.history.append(event)
            self.terminal_streams.add(saga_id)
            self.total_appends += 1
            return event

        def event_count(self, saga_id: str) -> int:
            return len(self.streams.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self.terminal_streams

        def event_exists(self, saga_id: str, event_id: EventId) -> bool:
            return any(ev.event_id == event_id for ev in self.streams.get(saga_id, []))

        def is_writable(self) -> bool:
            return self.writable

    def _ledger(self) -> FakeLedgerVault:
        fake_obj = self.get_fake(LedgerVault)
        assert isinstance(fake_obj, SagaCoordinatorImplTest.FakeLedgerVault)
        return fake_obj

    def _inventory(self) -> FakeInventoryLock:
        fake_obj = self.get_fake(InventoryLock)
        assert isinstance(fake_obj, SagaCoordinatorImplTest.FakeInventoryLock)
        return fake_obj

    def _journal(self) -> FakeAuditJournal:
        fake_obj = self.get_fake(AuditJournal)
        assert isinstance(fake_obj, SagaCoordinatorImplTest.FakeAuditJournal)
        return fake_obj

    def _all_journal_events(self) -> List[JournalEvent]:
        return list(self._journal().history)

    def test_configure_limits_rejects_non_positive_values(self) -> None:
        """Verify configuring non-positive active or per-account limits raises InvalidSagaStateError."""
        with self.assertRaises(InvalidSagaStateError):
            self.sut.configure_limits(0, 2)
        with self.assertRaises(InvalidSagaStateError):
            self.sut.configure_limits(-1, 2)
        with self.assertRaises(InvalidSagaStateError):
            self.sut.configure_limits(2, 0)
        with self.assertRaises(InvalidSagaStateError):
            self.sut.configure_limits(2, -3)

    def test_configure_limits_admits_queued_sagas_in_priority_and_submission_order(self) -> None:
        """Verify queued sagas are admitted in descending priority and ascending submission order."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 10)

        s_active = self.sut.start_saga(
            make_saga_id("s0"), plan.plan_id, make_idem_key("k0"), make_payload(), priority=1
        )
        s_q1 = self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload(), priority=2
        )
        s_q2 = self.sut.start_saga(
            make_saga_id("s2"), plan.plan_id, make_idem_key("k2"), make_payload(), priority=5
        )
        s_q3 = self.sut.start_saga(
            make_saga_id("s3"), plan.plan_id, make_idem_key("k3"), make_payload(), priority=5
        )

        self.assertEqual(s_active, SagaStatus.PENDING)
        self.assertEqual(s_q1, SagaStatus.QUEUED)
        self.assertEqual(s_q2, SagaStatus.QUEUED)
        self.assertEqual(s_q3, SagaStatus.QUEUED)
        self.assertEqual(self.sut.active_saga_ids(), (make_saga_id("s0"),))
        self.assertEqual(
            self.sut.queued_saga_ids(),
            (make_saga_id("s2"), make_saga_id("s3"), make_saga_id("s1")),
        )

        self.sut.configure_limits(3, 10)
        self.assertEqual(self.sut.saga_status(make_saga_id("s2")), SagaStatus.PENDING)
        self.assertEqual(self.sut.saga_status(make_saga_id("s3")), SagaStatus.PENDING)
        self.assertEqual(self.sut.saga_status(make_saga_id("s1")), SagaStatus.QUEUED)
        self.assertEqual(
            self.sut.active_saga_ids(),
            (make_saga_id("s0"), make_saga_id("s2"), make_saga_id("s3")),
        )
        self.assertEqual(self.sut.queued_saga_ids(), (make_saga_id("s1"),))

    def test_configure_limits_lowered_after_admission_preserves_admitted_and_queues_new(self) -> None:
        """Verify lowering limits after admission preserves active sagas and queues subsequent starts."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(3, 10)
        self.sut.start_saga(make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload())
        self.sut.start_saga(make_saga_id("s2"), plan.plan_id, make_idem_key("k2"), make_payload())

        self.sut.configure_limits(1, 10)
        self.assertEqual(self.sut.active_saga_ids(), (make_saga_id("s1"), make_saga_id("s2")))
        status_s3 = self.sut.start_saga(
            make_saga_id("s3"), plan.plan_id, make_idem_key("k3"), make_payload()
        )
        self.assertEqual(status_s3, SagaStatus.QUEUED)

    def test_register_saga_plan_success_and_duplicate_error(self) -> None:
        """Verify registering a valid plan stores it and duplicate registration raises DuplicatePlanError."""
        plan = make_simple_plan("plan-dup")
        self.assertFalse(self.sut.plan_exists(plan.plan_id))
        self.sut.register_saga_plan(plan)
        self.assertTrue(self.sut.plan_exists(plan.plan_id))

        with self.assertRaises(DuplicatePlanError):
            self.sut.register_saga_plan(plan)

    def test_register_saga_plan_rejects_empty_steps_and_negative_retries(self) -> None:
        """Verify empty steps or negative max_compensation_retries raises InvalidPlanError."""
        empty_plan = SagaPlan(plan_id=make_plan_id("empty"), steps=(), max_compensation_retries=0)
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(empty_plan)

        neg_retries_plan = make_simple_plan("neg-retries", retries=-1)
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(neg_retries_plan)

    def test_register_saga_plan_rejects_invalid_dag_structures(self) -> None:
        """Verify duplicate step IDs, unknown dependencies, and cycles raise InvalidPlanError."""
        s1 = make_step_id("s1")
        s2 = make_step_id("s2")
        s_missing = make_step_id("missing")

        dup_step_plan = SagaPlan(
            plan_id=make_plan_id("dup-step"),
            steps=(
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(dup_step_plan)

        unknown_dep_plan = SagaPlan(
            plan_id=make_plan_id("unknown-dep"),
            steps=(SagaStepDef(s1, (s_missing,), StepKind.NOOP, CompensationKind.NONE),),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(unknown_dep_plan)

        self_cycle_plan = SagaPlan(
            plan_id=make_plan_id("self-cycle"),
            steps=(SagaStepDef(s1, (s1,), StepKind.NOOP, CompensationKind.NONE),),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(self_cycle_plan)

        two_cycle_plan = SagaPlan(
            plan_id=make_plan_id("two-cycle"),
            steps=(
                SagaStepDef(s1, (s2,), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(s2, (s1,), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(two_cycle_plan)

    def test_register_saga_plan_validates_pivot_and_role_ordering_rules(self) -> None:
        """Verify invalid pivot counts, post-pivot compensatable steps, and non-NONE pivot compensations raise InvalidPlanError while disjoint branch pivots succeed."""
        s1 = make_step_id("s1")
        s2 = make_step_id("s2")

        two_pivots_on_path = SagaPlan(
            plan_id=make_plan_id("two-pivots-path"),
            steps=(
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(s2, (s1,), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(two_pivots_on_path)

        comp_after_pivot = SagaPlan(
            plan_id=make_plan_id("comp-after-pivot"),
            steps=(
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.HOLD_FUNDS,
                    CompensationKind.RELEASE_HOLD,
                    role=StepRole.COMPENSATABLE,
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(comp_after_pivot)

        comp_after_retriable = SagaPlan(
            plan_id=make_plan_id("comp-after-retriable"),
            steps=(
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.RETRIABLE),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.HOLD_FUNDS,
                    CompensationKind.RELEASE_HOLD,
                    role=StepRole.COMPENSATABLE,
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(comp_after_retriable)

        pivot_with_comp = SagaPlan(
            plan_id=make_plan_id("pivot-with-comp"),
            steps=(
                SagaStepDef(
                    s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD, role=StepRole.PIVOT
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(pivot_with_comp)

        retriable_with_comp = SagaPlan(
            plan_id=make_plan_id("retriable-with-comp"),
            steps=(
                SagaStepDef(
                    s1,
                    (),
                    StepKind.RESERVE_STOCK,
                    CompensationKind.RELEASE_STOCK,
                    role=StepRole.RETRIABLE,
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(retriable_with_comp)

        disjoint_pivots = SagaPlan(
            plan_id=make_plan_id("disjoint-pivots"),
            steps=(
                SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(s2, (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
            ),
        )
        self.sut.register_saga_plan(disjoint_pivots)
        self.assertTrue(self.sut.plan_exists(disjoint_pivots.plan_id))

    def test_register_saga_plan_rejects_invalid_action_compensation_target_pairings(self) -> None:
        """Verify incompatible action, compensation, and target_step pairings raise InvalidPlanError."""
        s1 = make_step_id("s1")
        s2 = make_step_id("s2")
        s_hold = make_step_id("hold")
        s_stock = make_step_id("stock")

        invalid_plans = [
            SagaPlan(
                make_plan_id("hold-release-stock"),
                (SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_STOCK),),
            ),
            SagaPlan(
                make_plan_id("reserve-release-hold"),
                (SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_HOLD),),
            ),
            SagaPlan(
                make_plan_id("noop-with-comp"),
                (SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.RELEASE_HOLD),),
            ),
            SagaPlan(
                make_plan_id("capture-no-target"),
                (SagaStepDef(s1, (), StepKind.CAPTURE_FUNDS, CompensationKind.NONE),),
            ),
            SagaPlan(
                make_plan_id("capture-wrong-target-kind"),
                (
                    SagaStepDef(s_stock, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                    SagaStepDef(
                        s2, (s_stock,), StepKind.CAPTURE_FUNDS, CompensationKind.NONE, target_step=s_stock
                    ),
                ),
            ),
            SagaPlan(
                make_plan_id("commit-no-target"),
                (SagaStepDef(s1, (), StepKind.COMMIT_STOCK, CompensationKind.NONE),),
            ),
            SagaPlan(
                make_plan_id("renew-wrong-target"),
                (
                    SagaStepDef(s_hold, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                    SagaStepDef(
                        s2, (s_hold,), StepKind.RENEW_LEASE, CompensationKind.NONE, target_step=s_hold
                    ),
                ),
            ),
            SagaPlan(
                make_plan_id("hold-with-target"),
                (
                    SagaStepDef(s1, (), StepKind.NOOP, CompensationKind.NONE),
                    SagaStepDef(
                        s2, (s1,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD, target_step=s1
                    ),
                ),
            ),
            SagaPlan(
                make_plan_id("commit-with-release"),
                (
                    SagaStepDef(s_stock, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                    SagaStepDef(
                        s2,
                        (s_stock,),
                        StepKind.COMMIT_STOCK,
                        CompensationKind.RELEASE_STOCK,
                        target_step=s_stock,
                    ),
                ),
            ),
            SagaPlan(
                make_plan_id("capture-target-not-prereq"),
                (
                    SagaStepDef(s_hold, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                    SagaStepDef(
                        s2, (), StepKind.CAPTURE_FUNDS, CompensationKind.NONE, target_step=s_hold
                    ),
                ),
            ),
        ]

        for bad_plan in invalid_plans:
            with self.assertRaises(InvalidPlanError):
                self.sut.register_saga_plan(bad_plan)

    def test_start_saga_unknown_plan_raises(self) -> None:
        """Verify starting a saga for an unregistered plan raises UnknownPlanError."""
        with self.assertRaises(UnknownPlanError):
            self.sut.start_saga(
                make_saga_id("s1"),
                make_plan_id("missing-plan"),
                make_idem_key("k1"),
                make_payload(),
            )

    def test_start_saga_invalid_payload_and_overrides_raise(self) -> None:
        """Verify empty identifiers, non-positive numbers, or duplicate override step IDs raise InvalidPayloadError."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)

        bad_payloads = [
            make_payload(account_id=""),
            make_payload(currency=""),
            make_payload(sku=""),
            make_payload(amount=0),
            make_payload(amount=-5),
            make_payload(quantity=0),
            make_payload(ttl_ticks=0),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id(""), "acct", "USD", 10, "sku", 1),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "", "USD", 10, "sku", 1),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "acct", "", 10, "sku", 1),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "acct", "USD", 0, "sku", 1),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "acct", "USD", 10, "", 1),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "acct", "USD", 10, "sku", 0),
                )
            ),
            make_payload(
                step_overrides=(
                    StepResourceOverride(make_step_id("s1"), "acct", "USD", 10, "sku", 1),
                    StepResourceOverride(make_step_id("s1"), "acct", "USD", 20, "sku", 2),
                )
            ),
        ]

        for idx, bad_payload in enumerate(bad_payloads):
            with self.assertRaises(InvalidPayloadError):
                self.sut.start_saga(
                    make_saga_id(f"bad-{idx}"),
                    plan.plan_id,
                    make_idem_key(f"k-bad-{idx}"),
                    bad_payload,
                )

    def test_start_saga_idempotency_replay_and_conflicts(self) -> None:
        """Verify identical replay returns current status while mismatched key or saga ID raises conflict errors."""
        plan = make_simple_plan("plan-a")
        plan_b = make_simple_plan("plan-b")
        self.sut.register_saga_plan(plan)
        self.sut.register_saga_plan(plan_b)
        payload = make_payload()

        status1 = self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), payload
        )
        self.assertEqual(status1, SagaStatus.PENDING)
        started_events = [
            ev for ev in self._all_journal_events() if ev.kind == JournalEventKind.SAGA_STARTED
        ]
        self.assertEqual(len(started_events), 1)
        event_count_before = len(self._all_journal_events())

        replay_status = self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), payload
        )
        self.assertEqual(replay_status, SagaStatus.PENDING)
        self.assertEqual(len(self._all_journal_events()), event_count_before)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(
                make_saga_id("s-other"), plan.plan_id, make_idem_key("k1"), payload
            )
        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(
                make_saga_id("s1"), plan_b.plan_id, make_idem_key("k1"), payload
            )
        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(
                make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload(amount=250)
            )
        with self.assertRaises(DuplicateSagaError):
            self.sut.start_saga(
                make_saga_id("s1"), plan.plan_id, make_idem_key("k-different"), payload
            )

        final_status = self.sut.run_to_completion(make_saga_id("s1"))
        self.assertEqual(final_status, SagaStatus.COMPLETED)
        replay_after = self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), payload
        )
        self.assertEqual(replay_after, SagaStatus.COMPLETED)

    def test_start_saga_quota_exceeded_and_freed_on_terminal(self) -> None:
        """Verify per-account active saga limit is enforced and reclaimed once a saga terminates."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(10, 1)

        self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload(account_id="acct-x")
        )
        with self.assertRaises(QuotaExceededError):
            self.sut.start_saga(
                make_saga_id("s2"),
                plan.plan_id,
                make_idem_key("k2"),
                make_payload(account_id="acct-x"),
            )

        self.sut.run_to_completion(make_saga_id("s1"))
        status_s2 = self.sut.start_saga(
            make_saga_id("s2"), plan.plan_id, make_idem_key("k2"), make_payload(account_id="acct-x")
        )
        self.assertEqual(status_s2, SagaStatus.PENDING)

    def test_start_saga_journal_io_error_leaves_state_unchanged(self) -> None:
        """Verify journal I/O error during start_saga raises CoordinatorIOException without mutating state."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        self._journal().writable = False

        with self.assertRaises(CoordinatorIOException):
            self.sut.start_saga(
                make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload()
            )

        self.assertIsNone(self.sut.saga_status(make_saga_id("s1")))
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(self.sut.queued_saga_ids(), ())

        self._journal().writable = True
        status = self.sut.start_saga(
            make_saga_id("s1"), plan.plan_id, make_idem_key("k1"), make_payload()
        )
        self.assertEqual(status, SagaStatus.PENDING)

    def test_step_and_run_preconditions_unknown_queued_terminal(self) -> None:
        """Verify step_saga, run_to_completion, and abort_saga enforce unknown, queued, and all terminal state preconditions."""
        plan = make_simple_plan("term-precond", retries=0)
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 10)

        with self.assertRaises(UnknownSagaError):
            self.sut.step_saga(make_saga_id("missing"))
        with self.assertRaises(UnknownSagaError):
            self.sut.run_to_completion(make_saga_id("missing"))

        s1 = make_saga_id("s1")
        s2 = make_saga_id("s2")
        self.sut.start_saga(s1, plan.plan_id, make_idem_key("k1"), make_payload())
        self.sut.start_saga(s2, plan.plan_id, make_idem_key("k2"), make_payload())

        with self.assertRaises(SagaQueuedError):
            self.sut.step_saga(s2)
        with self.assertRaises(SagaQueuedError):
            self.sut.run_to_completion(s2)

        self.assertEqual(self.sut.run_to_completion(s1), SagaStatus.COMPLETED)
        self.assertEqual(len(self._journal().terminal_streams), 1)
        self.assertEqual(self.sut.saga_status(s2), SagaStatus.PENDING)
        self.assertEqual(self.sut.active_saga_ids(), (s2,))
        self.assertEqual(self.sut.queued_saga_ids(), ())

        self.assertEqual(self.sut.abort_saga(s2), SagaStatus.COMPENSATED)

        s_failed = make_saga_id("s-failed-term")
        self._inventory().set_stock(make_sku("sku-empty"), 0)
        self._ledger().fail_release_count = 1
        self.sut.start_saga(
            s_failed, plan.plan_id, make_idem_key("kf"), make_payload(sku="sku-empty")
        )
        self.assertEqual(self.sut.run_to_completion(s_failed), SagaStatus.FAILED)

        for terminal_id in (s1, s2, s_failed):
            with self.assertRaises(SagaTerminalError):
                self.sut.step_saga(terminal_id)
            with self.assertRaises(SagaTerminalError):
                self.sut.run_to_completion(terminal_id)
            with self.assertRaises(SagaTerminalError):
                self.sut.abort_saga(terminal_id)

    def test_step_saga_forward_waves_lexicographical_order_and_overrides(self) -> None:
        """Verify forward waves execute ready steps in lexicographical order with step_overrides applied."""
        sb = make_step_id("b_hold")
        sa = make_step_id("a_reserve")
        sc = make_step_id("c_renew")
        sd = make_step_id("d_capture")
        se = make_step_id("e_commit")
        sf = make_step_id("f_noop")

        plan = SagaPlan(
            plan_id=make_plan_id("wave-plan"),
            steps=(
                SagaStepDef(sb, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(sa, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    sc, (sa, sb), StepKind.RENEW_LEASE, CompensationKind.NONE, target_step=sa
                ),
                SagaStepDef(
                    sd,
                    (sa, sb),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=sb,
                ),
                SagaStepDef(
                    se, (sc, sd), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step=sa
                ),
                SagaStepDef(sf, (sc, sd), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        self.sut.register_saga_plan(plan)

        payload = make_payload(
            account_id="acct-default",
            currency="USD",
            amount=100,
            sku="sku-default",
            quantity=2,
            ttl_ticks=5,
            step_overrides=(
                StepResourceOverride(sa, "acct-override", "EUR", 250, "sku-special", 4),
                StepResourceOverride(sb, "acct-vip", "GBP", 500, "sku-ignored", 1),
            ),
        )
        sid = make_saga_id("saga-waves")
        self.assertEqual(
            self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-wave"), payload),
            SagaStatus.PENDING,
        )

        status1 = self.sut.step_saga(sid)
        self.assertEqual(status1, SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(sid), (sa, sb))

        inv = self._inventory()
        led = self._ledger()
        self.assertEqual(len(inv.calls), 1)
        self.assertEqual(inv.calls[0][0], "reserve")
        self.assertEqual(inv.calls[0][2], "sku-special")
        self.assertEqual(inv.calls[0][3], "4")
        self.assertEqual(len(led.calls), 1)
        self.assertEqual(led.calls[0][0], "hold")
        self.assertEqual(led.calls[0][2], "acct-vip")
        self.assertEqual(led.calls[0][3], "GBP")
        self.assertEqual(led.calls[0][4], "500")

        step_completed_order = [
            ev.step_id
            for ev in self._all_journal_events()
            if ev.kind == JournalEventKind.STEP_COMPLETED
        ]
        self.assertEqual(step_completed_order, ["a_reserve", "b_hold"])

        status2 = self.sut.step_saga(sid)
        self.assertEqual(status2, SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(sid), (sa, sb, sc, sd))
        self.assertEqual(inv.calls[1][0], "extend_lease")
        self.assertEqual(led.calls[1][0], "capture")

        status3 = self.sut.step_saga(sid)
        self.assertEqual(status3, SagaStatus.COMPLETED)
        self.assertEqual(self.sut.completed_steps(sid), (sa, sb, sc, sd, se, sf))
        self.assertEqual(inv.calls[2][0], "commit")
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(len(self._journal().terminal_streams), 1)
        terminated = [
            ev for ev in self._all_journal_events() if ev.kind == JournalEventKind.SAGA_TERMINATED
        ]
        self.assertEqual(len(terminated), 1)

    def test_step_saga_halts_wave_on_failure_and_compensates_reverse_topologically(self) -> None:
        """Verify wave halts on first failure, retains prior completed legs, and compensates in reverse topological order."""
        s1 = make_step_id("s1_hold")
        s2a = make_step_id("s2_a_reserve")
        s2b = make_step_id("s2_b_hold_fail")
        s2c = make_step_id("s2_c_noop")

        plan = SagaPlan(
            plan_id=make_plan_id("halt-comp"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2a, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s2b, (s1,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2c, (s1,), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 5)

        self._ledger().set_balance(make_account_id("acct-1"), make_currency("USD"), 120)

        sid = make_saga_id("s-halt")
        s_queued = make_saga_id("s-next")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k1"), make_payload(amount=100))
        self.sut.start_saga(s_queued, plan.plan_id, make_idem_key("k2"), make_payload(amount=50))

        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(sid), (s1,))

        status_after_fail = self.sut.step_saga(sid)
        self.assertEqual(status_after_fail, SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.completed_steps(sid), (s1, s2a))
        failed_events = [
            ev.step_id
            for ev in self._all_journal_events()
            if ev.kind == JournalEventKind.STEP_FAILED
        ]
        self.assertEqual(failed_events, ["s2_b_hold_fail"])

        status_comp_1 = self.sut.step_saga(sid)
        self.assertEqual(status_comp_1, SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.compensated_steps(sid), (s2a,))

        status_comp_2 = self.sut.step_saga(sid)
        self.assertEqual(status_comp_2, SagaStatus.COMPENSATED)
        self.assertEqual(set(self.sut.compensated_steps(sid)), {s1, s2a})
        comp_events = [
            ev.step_id
            for ev in self._all_journal_events()
            if ev.kind == JournalEventKind.STEP_COMPENSATED
        ]
        self.assertEqual(comp_events, ["s2_a_reserve", "s1_hold"])
        self.assertEqual(
            self._ledger().available_balance(make_account_id("acct-1"), make_currency("USD")), 120
        )
        self.assertEqual(self._inventory().available_stock(make_sku("sku-1")), 10_000)
        self.assertEqual(self.sut.saga_status(s_queued), SagaStatus.PENDING)

    def test_compensation_omits_release_superseded_by_capture_or_commit(self) -> None:
        """Verify completed captures and commits suppress superseded hold and stock release compensations."""
        s_hold = make_step_id("s1_hold")
        s_cap = make_step_id("s2_capture")
        s_res = make_step_id("s3_reserve")
        s_com = make_step_id("s4_commit")
        s_fail = make_step_id("s5_fail")

        plan = SagaPlan(
            plan_id=make_plan_id("superseded-plan"),
            steps=(
                SagaStepDef(s_hold, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    s_cap,
                    (s_hold,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=s_hold,
                ),
                SagaStepDef(s_res, (s_cap,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s_com, (s_res,), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step=s_res
                ),
                SagaStepDef(s_fail, (s_com,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)
        self._ledger().set_balance(make_account_id("acct-1"), make_currency("USD"), 150)

        sid = make_saga_id("s-super")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-super"), make_payload(amount=100))
        final_status = self.sut.run_to_completion(sid)

        self.assertEqual(final_status, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid), (s_cap,))
        ledger_ops = [c[0] for c in self._ledger().calls]
        inv_ops = [c[0] for c in self._inventory().calls]
        self.assertNotIn("release", ledger_ops)
        self.assertIn("refund", ledger_ops)
        self.assertNotIn("release", inv_ops)
        self.assertEqual(
            self._ledger().available_balance(make_account_id("acct-1"), make_currency("USD")), 150
        )

    def test_compensation_retries_and_seals_failed_when_exhausted(self) -> None:
        """Verify compensation retries transient faults up to max_compensation_retries and seals FAILED when exhausted."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_reserve_fail")

        plan = SagaPlan(
            plan_id=make_plan_id("comp-retry-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 5)

        self._inventory().set_stock(make_sku("sku-fail"), 0)
        self._ledger().fail_release_count = 1
        sid_ok = make_saga_id("s-retry-ok")
        self.sut.start_saga(
            sid_ok, plan.plan_id, make_idem_key("k-ok"), make_payload(sku="sku-fail")
        )
        self.assertEqual(self.sut.run_to_completion(sid_ok), SagaStatus.COMPENSATED)
        ok_releases = [c for c in self._ledger().calls if c[0] == "release"]
        self.assertEqual(len(ok_releases), 2)

        self._ledger().calls.clear()
        events_before_fail = len(self._all_journal_events())
        terminals_before_fail = len(self._journal().terminal_streams)
        self._ledger().fail_release_count = 5
        sid_fail = make_saga_id("s-retry-fail")
        sid_queued = make_saga_id("s-waiting")
        self.sut.start_saga(
            sid_fail, plan.plan_id, make_idem_key("k-fail"), make_payload(sku="sku-fail")
        )
        self.sut.start_saga(
            sid_queued, plan.plan_id, make_idem_key("k-wait"), make_payload(sku="sku-1")
        )

        self.assertEqual(self.sut.run_to_completion(sid_fail), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid_fail), ())
        self.assertEqual(self.sut.saga_status(sid_queued), SagaStatus.PENDING)
        fail_releases = [c for c in self._ledger().calls if c[0] == "release"]
        self.assertEqual(len(fail_releases), 2)
        new_events = self._all_journal_events()[events_before_fail:]
        failed_steps = [
            ev.step_id for ev in new_events if ev.kind == JournalEventKind.STEP_FAILED
        ]
        self.assertIn("s1_hold", failed_steps)
        sealed_new = [
            ev for ev in new_events if ev.kind == JournalEventKind.SAGA_TERMINATED
        ]
        self.assertEqual(len(sealed_new), 1)
        self.assertEqual(len(self._journal().terminal_streams), terminals_before_fail + 1)
        self.assertIn(sealed_new[0].saga_id, self._journal().terminal_streams)

    def test_post_pivot_retriable_retries_and_skips_pre_pivot_compensation(self) -> None:
        """Verify post-pivot retriable steps retry on operational errors and seal FAILED without pre-pivot compensation."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_pivot_cap")
        s3 = make_step_id("s3_post_reserve")

        plan = SagaPlan(
            plan_id=make_plan_id("pivot-plan"),
            steps=(
                SagaStepDef(
                    s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD, role=StepRole.COMPENSATABLE
                ),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.NONE,
                    target_step=s1,
                    role=StepRole.PIVOT,
                ),
                SagaStepDef(
                    s3,
                    (s2,),
                    StepKind.RESERVE_STOCK,
                    CompensationKind.NONE,
                    role=StepRole.RETRIABLE,
                ),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(plan)

        self._inventory().fail_reserve_count = 1
        sid_ok = make_saga_id("s-pivot-ok")
        self.sut.start_saga(sid_ok, plan.plan_id, make_idem_key("kp1"), make_payload())
        self.assertEqual(self.sut.run_to_completion(sid_ok), SagaStatus.COMPLETED)

        self._inventory().fail_reserve_count = 5
        sid_fail = make_saga_id("s-pivot-fail")
        self.sut.start_saga(sid_fail, plan.plan_id, make_idem_key("kp2"), make_payload())
        self.assertEqual(self.sut.run_to_completion(sid_fail), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid_fail), ())
        ledger_ops = [c[0] for c in self._ledger().calls]
        self.assertNotIn("release", ledger_ops)
        self.assertNotIn("refund", ledger_ops)

    def test_pivot_step_failure_compensates_pre_pivot_steps(self) -> None:
        """Verify failure of the pivot step itself still compensates completed pre-pivot steps."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_pivot_cap")

        plan = SagaPlan(
            plan_id=make_plan_id("pivot-fail-plan"),
            steps=(
                SagaStepDef(
                    s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD, role=StepRole.COMPENSATABLE
                ),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.NONE,
                    target_step=s1,
                    role=StepRole.PIVOT,
                ),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(plan)
        self._ledger().fail_capture_count = 1

        sid = make_saga_id("s-pivot-err")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("kp-err"), make_payload())
        self.assertEqual(self.sut.run_to_completion(sid), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid), (s1,))

    def test_step_saga_and_run_to_completion_journal_io_error(self) -> None:
        """Verify journal I/O failures during step_saga or run_to_completion raise CoordinatorIOException."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        s1 = make_saga_id("s-io-step")
        s2 = make_saga_id("s-io-run")
        self.sut.start_saga(s1, plan.plan_id, make_idem_key("k1"), make_payload())
        self.sut.start_saga(s2, plan.plan_id, make_idem_key("k2"), make_payload())

        self._journal().writable = False
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(s1)
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(s2)

    def test_abort_saga_preconditions_and_paths(self) -> None:
        """Verify abort_saga preconditions, queued/no-op direct compensation, and active pre-pivot compensation."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_pivot")
        s3 = make_step_id("s3_post")
        pivot_plan = SagaPlan(
            plan_id=make_plan_id("abort-pivot-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.NONE,
                    target_step=s1,
                    role=StepRole.PIVOT,
                ),
                SagaStepDef(s3, (s2,), StepKind.NOOP, CompensationKind.NONE, role=StepRole.RETRIABLE),
            ),
        )
        self.sut.register_saga_plan(pivot_plan)
        self.sut.configure_limits(2, 10)

        with self.assertRaises(UnknownSagaError):
            self.sut.abort_saga(make_saga_id("missing"))

        sid_done = make_saga_id("s-done")
        self.sut.start_saga(sid_done, pivot_plan.plan_id, make_idem_key("kd"), make_payload())
        self.sut.run_to_completion(sid_done)
        with self.assertRaises(SagaTerminalError):
            self.sut.abort_saga(sid_done)

        sid_pivot = make_saga_id("s-piv")
        self.sut.start_saga(sid_pivot, pivot_plan.plan_id, make_idem_key("kp"), make_payload())
        self.sut.step_saga(sid_pivot)
        self.sut.step_saga(sid_pivot)
        with self.assertRaises(PivotReachedError):
            self.sut.abort_saga(sid_pivot)

        sid_no_comp = make_saga_id("s-nocomp")
        sid_queued = make_saga_id("s-queued")
        self.sut.start_saga(sid_no_comp, pivot_plan.plan_id, make_idem_key("kn"), make_payload())
        self.sut.start_saga(sid_queued, pivot_plan.plan_id, make_idem_key("kq"), make_payload())

        self.assertEqual(self.sut.abort_saga(sid_queued), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.queued_saga_ids(), ())

        sid_queued2 = make_saga_id("s-queued-2")
        self.sut.start_saga(sid_queued2, pivot_plan.plan_id, make_idem_key("kq2"), make_payload())
        events_before_no_comp = len(self._all_journal_events())
        terminals_before_no_comp = len(self._journal().terminal_streams)
        self.assertEqual(self.sut.abort_saga(sid_no_comp), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(sid_queued2), SagaStatus.PENDING)
        no_comp_events = self._all_journal_events()[events_before_no_comp:]
        self.assertTrue(any(ev.kind == JournalEventKind.STEP_FAILED for ev in no_comp_events))
        self.assertTrue(any(ev.kind == JournalEventKind.SAGA_TERMINATED for ev in no_comp_events))
        self.assertEqual(len(self._journal().terminal_streams), terminals_before_no_comp + 1)

        self.assertEqual(self.sut.run_to_completion(sid_queued2), SagaStatus.COMPLETED)

        sid_comp = make_saga_id("s-comp")
        self.assertEqual(
            self.sut.start_saga(sid_comp, pivot_plan.plan_id, make_idem_key("kc"), make_payload()),
            SagaStatus.PENDING,
        )
        self.sut.step_saga(sid_comp)
        events_before_comp_abort = len(self._all_journal_events())
        terminals_before_comp_abort = len(self._journal().terminal_streams)
        self.assertEqual(self.sut.abort_saga(sid_comp), SagaStatus.COMPENSATING)
        comp_abort_events = self._all_journal_events()[events_before_comp_abort:]
        self.assertTrue(any(ev.kind == JournalEventKind.STEP_FAILED for ev in comp_abort_events))
        self.assertEqual(len(self._journal().terminal_streams), terminals_before_comp_abort)
        self.assertEqual(self.sut.run_to_completion(sid_comp), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid_comp), (s1,))

    def test_abort_saga_journal_io_error(self) -> None:
        """Verify abort_saga raises CoordinatorIOException on journal persistence failure."""
        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        sid = make_saga_id("s-abort-io")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("kai"), make_payload())
        self._journal().writable = False

        with self.assertRaises(CoordinatorIOException):
            self.sut.abort_saga(sid)

    def test_requeue_failed_saga_preconditions(self) -> None:
        """Verify requeue_failed_saga enforces extra_retries, unknown, non-failed state, and pivot preconditions."""
        s1 = make_step_id("s1")
        s2 = make_step_id("s2")
        s3 = make_step_id("s3")
        pivot_plan = SagaPlan(
            plan_id=make_plan_id("req-precond"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    s2,
                    (s1,),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.NONE,
                    target_step=s1,
                    role=StepRole.PIVOT,
                ),
                SagaStepDef(
                    s3, (s2,), StepKind.RESERVE_STOCK, CompensationKind.NONE, role=StepRole.RETRIABLE
                ),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(pivot_plan)
        self.sut.configure_limits(1, 10)

        with self.assertRaises(InvalidPayloadError):
            self.sut.requeue_failed_saga(make_saga_id("any"), 0)
        with self.assertRaises(InvalidPayloadError):
            self.sut.requeue_failed_saga(make_saga_id("any"), -2)
        with self.assertRaises(UnknownSagaError):
            self.sut.requeue_failed_saga(make_saga_id("missing"), 1)

        sid_pending = make_saga_id("s-pend")
        sid_queued = make_saga_id("s-que")
        self.sut.start_saga(sid_pending, pivot_plan.plan_id, make_idem_key("kp"), make_payload())
        self.sut.start_saga(sid_queued, pivot_plan.plan_id, make_idem_key("kq"), make_payload())
        with self.assertRaises(InvalidSagaStateError):
            self.sut.requeue_failed_saga(sid_pending, 1)
        with self.assertRaises(InvalidSagaStateError):
            self.sut.requeue_failed_saga(sid_queued, 1)

        self.assertEqual(self.sut.run_to_completion(sid_pending), SagaStatus.COMPLETED)
        with self.assertRaises(InvalidSagaStateError):
            self.sut.requeue_failed_saga(sid_pending, 1)

        self.assertEqual(self.sut.run_to_completion(sid_queued), SagaStatus.COMPLETED)
        self._inventory().fail_reserve_count = 1
        sid_post_pivot_fail = make_saga_id("s-post-fail")
        self.assertEqual(
            self.sut.start_saga(
                sid_post_pivot_fail, pivot_plan.plan_id, make_idem_key("kpf"), make_payload()
            ),
            SagaStatus.PENDING,
        )
        self.assertEqual(self.sut.run_to_completion(sid_post_pivot_fail), SagaStatus.FAILED)
        with self.assertRaises(PivotReachedError):
            self.sut.requeue_failed_saga(sid_post_pivot_fail, 1)

    def test_requeue_failed_saga_epoch_reopen_and_partial_compensation(self) -> None:
        """Verify requeuing a failed pre-pivot saga opens a new journal epoch and compensates only remaining steps."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_reserve")
        s3 = make_step_id("s3_fail")
        plan = SagaPlan(
            plan_id=make_plan_id("requeue-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s3, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(plan)
        self._ledger().set_balance(make_account_id("acct-1"), make_currency("USD"), 120)

        sid = make_saga_id("s-req")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-req"), make_payload(amount=100))
        self.sut.step_saga(sid)
        self.sut.step_saga(sid)

        self._ledger().fail_release_count = 1
        self.assertEqual(self.sut.run_to_completion(sid), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid), (s2,))
        sealed_streams_before = set(self._journal().terminal_streams)
        self.assertEqual(len(sealed_streams_before), 1)

        self._ledger().fail_release_count = 5
        reopened_status = self.sut.requeue_failed_saga(sid, extra_retries=1)
        self.assertEqual(reopened_status, SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.run_to_completion(sid), SagaStatus.FAILED)

        self._ledger().fail_release_count = 1
        self._ledger().calls.clear()
        self.assertEqual(self.sut.requeue_failed_saga(sid, extra_retries=1), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.run_to_completion(sid), SagaStatus.COMPENSATED)
        requeue_releases = [c for c in self._ledger().calls if c[0] == "release"]
        self.assertEqual(len(requeue_releases), 2)
        self.assertEqual(set(self.sut.compensated_steps(sid)), {s1, s2})
        comp_events = [
            ev.step_id
            for ev in self._all_journal_events()
            if ev.kind == JournalEventKind.STEP_COMPENSATED
        ]
        self.assertEqual(comp_events, ["s2_reserve", "s1_hold"])
        self.assertGreaterEqual(len(self._journal().terminal_streams), 2)

    def test_recover_saga_precondition_and_io_error(self) -> None:
        """Verify recover_saga raises UnknownSagaError on missing saga and CoordinatorIOException on journal read error."""
        with self.assertRaises(UnknownSagaError):
            self.sut.recover_saga(make_saga_id("missing"))

        plan = make_simple_plan()
        self.sut.register_saga_plan(plan)
        sid = make_saga_id("s-rec-io")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-rio"), make_payload())
        self._journal().fail_read_count = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.recover_saga(sid)

    def test_recover_saga_seals_failed_on_unsealed_step_failed_event(self) -> None:
        """Verify recover_saga seals FAILED when an unsealed STEP_FAILED exists for an uncompensated completed step."""
        plan = make_simple_plan("rec-fail-plan", retries=0)
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 5)
        self._inventory().set_stock(make_sku("sku-0"), 0)

        sid = make_saga_id("s-unsealed")
        s_queued = make_saga_id("s-queued")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k1"), make_payload(sku="sku-0"))
        self.sut.start_saga(s_queued, plan.plan_id, make_idem_key("k2"), make_payload(sku="sku-1"))

        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.COMPENSATING)

        self._ledger().fail_release_count = 1
        self._journal().fail_mark_terminal_count = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(sid)

        self.assertEqual(len(self._journal().terminal_streams), 0)
        recovered_status = self.sut.recover_saga(sid)
        self.assertEqual(recovered_status, SagaStatus.FAILED)
        self.assertEqual(len(self._journal().terminal_streams), 1)
        self.assertEqual(self.sut.saga_status(s_queued), SagaStatus.PENDING)

    def test_recover_saga_extends_uncommitted_leases_and_completes(self) -> None:
        """Verify recover_saga extends active uncommitted RESERVE_STOCK leases and completes remaining work."""
        s1 = make_step_id("s1_reserve")
        s2 = make_step_id("s2_hold")
        plan = SagaPlan(
            plan_id=make_plan_id("rec-extend-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s2, (s1,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)

        sid = make_saga_id("s-rec-lease")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-rl"), make_payload(ttl_ticks=5))
        self.assertEqual(self.sut.step_saga(sid), SagaStatus.RUNNING)

        lease_ids = list(self._inventory().leases.keys())
        self.assertEqual(len(lease_ids), 1)
        lease_id = lease_ids[0]
        self.assertEqual(self._inventory().lease_ttl(lease_id), 5)

        recovered_status = self.sut.recover_saga(sid)
        self.assertEqual(recovered_status, SagaStatus.COMPLETED)
        self.assertGreater(self._inventory().lease_ttl(lease_id), 5)
        extend_calls = [c for c in self._inventory().calls if c[0] == "extend_lease"]
        self.assertEqual(len(extend_calls), 1)

    def test_recover_saga_skips_extend_for_committed_lease_and_drives_compensating(self) -> None:
        """Verify recover_saga does not extend committed leases and drives compensating sagas to completion."""
        s1 = make_step_id("s1_reserve")
        s2 = make_step_id("s2_commit")
        s3 = make_step_id("s3_hold")
        plan_commit = SagaPlan(
            plan_id=make_plan_id("rec-committed-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    s2, (s1,), StepKind.COMMIT_STOCK, CompensationKind.NONE, target_step=s1
                ),
                SagaStepDef(s3, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan_commit)

        sid_c = make_saga_id("s-rec-committed")
        self.sut.start_saga(sid_c, plan_commit.plan_id, make_idem_key("krc"), make_payload())
        self.sut.step_saga(sid_c)
        self.sut.step_saga(sid_c)
        self.assertEqual(self.sut.recover_saga(sid_c), SagaStatus.COMPLETED)
        extend_calls = [c for c in self._inventory().calls if c[0] == "extend_lease"]
        self.assertEqual(extend_calls, [])

        simple_plan = make_simple_plan("rec-comp-plan")
        self.sut.register_saga_plan(simple_plan)
        sid_abort = make_saga_id("s-rec-comp")
        self.sut.start_saga(sid_abort, simple_plan.plan_id, make_idem_key("krab"), make_payload())
        self.sut.step_saga(sid_abort)
        self.assertEqual(self.sut.abort_saga(sid_abort), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.recover_saga(sid_abort), SagaStatus.COMPENSATED)

    def test_recover_saga_across_multiple_journal_epochs(self) -> None:
        """Verify recover_saga reconciles history across multiple journal epochs after requeue_failed_saga."""
        s1 = make_step_id("s1_hold")
        s2 = make_step_id("s2_reserve")
        s3 = make_step_id("s3_fail")
        plan = SagaPlan(
            plan_id=make_plan_id("rec-multi-epoch"),
            steps=(
                SagaStepDef(s1, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s2, (s1,), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s3, (s2,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
            max_compensation_retries=0,
        )
        self.sut.register_saga_plan(plan)
        self._ledger().set_balance(make_account_id("acct-1"), make_currency("USD"), 120)

        sid = make_saga_id("s-rec-epoch")
        self.sut.start_saga(sid, plan.plan_id, make_idem_key("k-re"), make_payload(amount=100))
        self.sut.step_saga(sid)
        self.sut.step_saga(sid)

        self._ledger().fail_release_count = 1
        self.assertEqual(self.sut.run_to_completion(sid), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid), (s2,))
        self.assertEqual(len(self._journal().terminal_streams), 1)

        self.assertEqual(self.sut.requeue_failed_saga(sid, extra_retries=1), SagaStatus.COMPENSATING)
        self._inventory().calls.clear()
        self.assertEqual(self.sut.recover_saga(sid), SagaStatus.COMPENSATED)
        self.assertEqual(set(self.sut.compensated_steps(sid)), {s1, s2})
        self.assertEqual([c for c in self._inventory().calls if c[0] == "release"], [])
        self.assertGreaterEqual(len(self._journal().terminal_streams), 2)

        sid2 = make_saga_id("s-rec-epoch-fail")
        self.sut.start_saga(sid2, plan.plan_id, make_idem_key("k-re2"), make_payload(amount=100))
        self.sut.step_saga(sid2)
        self.sut.step_saga(sid2)
        self._ledger().fail_release_count = 1
        self.assertEqual(self.sut.run_to_completion(sid2), SagaStatus.FAILED)
        self.assertEqual(self.sut.requeue_failed_saga(sid2, extra_retries=1), SagaStatus.COMPENSATING)

        self._ledger().fail_release_count = 5
        self._journal().fail_mark_terminal_count = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.run_to_completion(sid2)
        terminals_before_rec = len(self._journal().terminal_streams)
        self.assertEqual(self.sut.recover_saga(sid2), SagaStatus.FAILED)
        self.assertEqual(len(self._journal().terminal_streams), terminals_before_rec + 1)

    def test_step_saga_no_compensable_failure_and_seal_retry(self) -> None:
        """Verify pre-pivot failure without compensable steps seals COMPENSATED and terminal seal retries with zero remaining compensations."""
        self.sut.configure_limits(1, 10)
        plan_first_fail = make_simple_plan("first-step-fail", retries=0)
        self.sut.register_saga_plan(plan_first_fail)

        self._ledger().set_balance(make_account_id("acct-empty"), make_currency("USD"), 10)
        sid_imm = make_saga_id("s-imm-fail")
        sid_q1 = make_saga_id("s-q1")
        self.sut.start_saga(
            sid_imm,
            plan_first_fail.plan_id,
            make_idem_key("k-imm"),
            make_payload(account_id="acct-empty", amount=100),
        )
        self.sut.start_saga(
            sid_q1,
            plan_first_fail.plan_id,
            make_idem_key("k-q1"),
            make_payload(account_id="acct-rich", amount=100),
        )
        self.assertEqual(self.sut.step_saga(sid_imm), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(sid_q1), SagaStatus.PENDING)
        self.assertEqual(self.sut.run_to_completion(sid_q1), SagaStatus.COMPLETED)

        s_noop = make_step_id("s1_noop")
        s_hold = make_step_id("s2_hold_fail")
        plan_noop = SagaPlan(
            plan_id=make_plan_id("noop-then-fail"),
            steps=(
                SagaStepDef(s_noop, (), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(s_hold, (s_noop,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan_noop)
        sid_noop = make_saga_id("s-noop-fail")
        sid_q2 = make_saga_id("s-q2")
        self.sut.start_saga(
            sid_noop,
            plan_noop.plan_id,
            make_idem_key("k-nf"),
            make_payload(account_id="acct-empty", amount=100),
        )
        self.sut.start_saga(
            sid_q2,
            plan_first_fail.plan_id,
            make_idem_key("k-q2"),
            make_payload(account_id="acct-rich", amount=100),
        )
        self.assertEqual(self.sut.step_saga(sid_noop), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid_noop), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(sid_q2), SagaStatus.PENDING)
        self.assertEqual(self.sut.run_to_completion(sid_q2), SagaStatus.COMPLETED)

        self._inventory().set_stock(make_sku("sku-zero"), 0)
        sid_seal = make_saga_id("s-seal-retry")
        sid_q3 = make_saga_id("s-q3")
        self.sut.start_saga(
            sid_seal,
            plan_first_fail.plan_id,
            make_idem_key("k-seal"),
            make_payload(account_id="acct-rich", sku="sku-zero"),
        )
        self.sut.start_saga(
            sid_q3,
            plan_first_fail.plan_id,
            make_idem_key("k-q3"),
            make_payload(account_id="acct-rich", sku="sku-1"),
        )
        self.assertEqual(self.sut.step_saga(sid_seal), SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(sid_seal), SagaStatus.COMPENSATING)
        self._journal().fail_mark_terminal_count = 1
        with self.assertRaises(CoordinatorIOException):
            self.sut.step_saga(sid_seal)
        self.assertEqual(self.sut.saga_status(sid_seal), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.compensated_steps(sid_seal), (make_step_id("s1"),))

        self.assertEqual(self.sut.run_to_completion(sid_seal), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(sid_q3), SagaStatus.PENDING)

    def test_recover_saga_terminal_and_queued_statuses(self) -> None:
        """Verify recover_saga preserves COMPLETED, COMPENSATED, FAILED, and QUEUED statuses without mutating state."""
        plan = make_simple_plan("rec-status-plan", retries=0)
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(2, 10)

        sid_comp = make_saga_id("s-rec-done")
        self.sut.start_saga(sid_comp, plan.plan_id, make_idem_key("krd"), make_payload())
        self.assertEqual(self.sut.run_to_completion(sid_comp), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.recover_saga(sid_comp), SagaStatus.COMPLETED)

        sid_aborted = make_saga_id("s-rec-aborted")
        self.sut.start_saga(sid_aborted, plan.plan_id, make_idem_key("kra"), make_payload())
        self.assertEqual(self.sut.abort_saga(sid_aborted), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.recover_saga(sid_aborted), SagaStatus.COMPENSATED)

        self._inventory().set_stock(make_sku("sku-empty"), 0)
        self._ledger().fail_release_count = 1
        sid_failed = make_saga_id("s-rec-failed")
        self.sut.start_saga(
            sid_failed, plan.plan_id, make_idem_key("krf"), make_payload(sku="sku-empty")
        )
        self.assertEqual(self.sut.run_to_completion(sid_failed), SagaStatus.FAILED)
        self.assertEqual(self.sut.recover_saga(sid_failed), SagaStatus.FAILED)

        self.sut.configure_limits(1, 10)
        sid_active = make_saga_id("s-rec-active")
        sid_queued = make_saga_id("s-rec-queued")
        self.sut.start_saga(sid_active, plan.plan_id, make_idem_key("kr-act"), make_payload())
        self.assertEqual(
            self.sut.start_saga(sid_queued, plan.plan_id, make_idem_key("kr-que"), make_payload()),
            SagaStatus.QUEUED,
        )
        self.assertEqual(self.sut.recover_saga(sid_queued), SagaStatus.QUEUED)
        self.assertEqual(self.sut.queued_saga_ids(), (sid_queued,))

    def test_recover_saga_extend_lease_timeout_and_expired_lease(self) -> None:
        """Verify recover_saga handles extend_lease timeouts (retry and exhaustion) and LeaseExpiredError in pre-pivot and post-pivot sagas."""
        s1 = make_step_id("s1_reserve")
        s2 = make_step_id("s2_hold")
        pre_plan = SagaPlan(
            plan_id=make_plan_id("rec-pre-lease-plan"),
            steps=(
                SagaStepDef(s1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(s2, (s1,), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(pre_plan)

        sid_retry_ok = make_saga_id("s-ext-retry-ok")
        self.sut.start_saga(sid_retry_ok, pre_plan.plan_id, make_idem_key("ke1"), make_payload())
        self.sut.step_saga(sid_retry_ok)
        self._inventory().fail_extend_count = 1
        self.assertEqual(self.sut.recover_saga(sid_retry_ok), SagaStatus.COMPLETED)

        sid_ext_exhaust = make_saga_id("s-ext-exhaust")
        self.sut.start_saga(sid_ext_exhaust, pre_plan.plan_id, make_idem_key("ke2"), make_payload())
        self.sut.step_saga(sid_ext_exhaust)
        self._inventory().fail_extend_count = 5
        self.assertEqual(self.sut.recover_saga(sid_ext_exhaust), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid_ext_exhaust), (s1,))

        self._inventory().fail_extend_count = 0
        sid_pre_expired = make_saga_id("s-pre-expired")
        self.sut.start_saga(sid_pre_expired, pre_plan.plan_id, make_idem_key("ke3"), make_payload())
        self.sut.step_saga(sid_pre_expired)
        last_pre_lease = list(self._inventory().leases.keys())[-1]
        self._inventory().expire_lease(last_pre_lease)
        self.assertEqual(self.sut.recover_saga(sid_pre_expired), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid_pre_expired), ())

        s0_h = make_step_id("s0_hold")
        s1_nr = make_step_id("s1_reserve_none")
        s2_nf = make_step_id("s2_noop")
        pre_nocomp_plan = SagaPlan(
            plan_id=make_plan_id("rec-pre-lease-nocomp"),
            steps=(
                SagaStepDef(s0_h, (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(s1_nr, (s0_h,), StepKind.RESERVE_STOCK, CompensationKind.NONE),
                SagaStepDef(s2_nf, (s1_nr,), StepKind.NOOP, CompensationKind.NONE),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(pre_nocomp_plan)
        sid_pre_exp_comp = make_saga_id("s-pre-expired-comp")
        self.sut.start_saga(
            sid_pre_exp_comp, pre_nocomp_plan.plan_id, make_idem_key("ke3b"), make_payload()
        )
        self.sut.step_saga(sid_pre_exp_comp)
        self.sut.step_saga(sid_pre_exp_comp)
        last_nocomp_lease = list(self._inventory().leases.keys())[-1]
        self._inventory().expire_lease(last_nocomp_lease)
        self.assertEqual(self.sut.recover_saga(sid_pre_exp_comp), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(sid_pre_exp_comp), (s0_h,))

        p1 = make_step_id("p1_reserve")
        p2 = make_step_id("p2_pivot")
        p3 = make_step_id("p3_retriable")
        post_plan = SagaPlan(
            plan_id=make_plan_id("rec-post-lease-plan"),
            steps=(
                SagaStepDef(
                    p1, (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK, role=StepRole.COMPENSATABLE
                ),
                SagaStepDef(p2, (p1,), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(
                    p3, (p2,), StepKind.HOLD_FUNDS, CompensationKind.NONE, role=StepRole.RETRIABLE
                ),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(post_plan)

        sid_post_timeout = make_saga_id("s-post-ext-timeout")
        self.sut.start_saga(
            sid_post_timeout, post_plan.plan_id, make_idem_key("ke4"), make_payload()
        )
        self.sut.step_saga(sid_post_timeout)
        self.sut.step_saga(sid_post_timeout)
        self._inventory().fail_extend_count = 5
        self.assertEqual(self.sut.recover_saga(sid_post_timeout), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid_post_timeout), ())

        self._inventory().fail_extend_count = 0
        sid_post_expired = make_saga_id("s-post-expired")
        self.sut.start_saga(
            sid_post_expired, post_plan.plan_id, make_idem_key("ke5"), make_payload()
        )
        self.sut.step_saga(sid_post_expired)
        self.sut.step_saga(sid_post_expired)
        last_post_lease = list(self._inventory().leases.keys())[-1]
        self._inventory().expire_lease(last_post_lease)
        self.assertEqual(self.sut.recover_saga(sid_post_expired), SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(sid_post_expired), ())

    def test_submit_saga_batch_validation_and_atomicity(self) -> None:
        """Verify invalid batches, unknown plans, invalid payloads, conflicts, and quota violations fail atomically."""
        plan = make_simple_plan("batch-plan")
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(10, 2)

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch([])
        self.assertEqual(self._journal().total_appends, 0)

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("dup"), plan.plan_id, make_idem_key("k1"), make_payload()
                    ),
                    SagaBatchItem(
                        make_saga_id("dup"), plan.plan_id, make_idem_key("k2"), make_payload()
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("dup")))
        self.assertEqual(self._journal().total_appends, 0)

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"), plan.plan_id, make_idem_key("dup-k"), make_payload()
                    ),
                    SagaBatchItem(
                        make_saga_id("b2"), plan.plan_id, make_idem_key("dup-k"), make_payload()
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, 0)

        with self.assertRaises(UnknownPlanError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"), plan.plan_id, make_idem_key("k1"), make_payload()
                    ),
                    SagaBatchItem(
                        make_saga_id("b2"),
                        make_plan_id("missing"),
                        make_idem_key("k2"),
                        make_payload(),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, 0)

        with self.assertRaises(InvalidPayloadError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"), plan.plan_id, make_idem_key("k1"), make_payload()
                    ),
                    SagaBatchItem(
                        make_saga_id("b2"),
                        plan.plan_id,
                        make_idem_key("k2"),
                        make_payload(amount=0),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, 0)

        with self.assertRaises(QuotaExceededError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("q1"),
                        plan.plan_id,
                        make_idem_key("kq1"),
                        make_payload(account_id="acct-quota"),
                    ),
                    SagaBatchItem(
                        make_saga_id("q2"),
                        plan.plan_id,
                        make_idem_key("kq2"),
                        make_payload(account_id="acct-quota"),
                    ),
                    SagaBatchItem(
                        make_saga_id("q3"),
                        plan.plan_id,
                        make_idem_key("kq3"),
                        make_payload(account_id="acct-quota"),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("q1")))
        self.assertEqual(self._journal().total_appends, 0)

        self.sut.start_saga(
            make_saga_id("existing"),
            plan.plan_id,
            make_idem_key("k-existing"),
            make_payload(account_id="acct-existing"),
        )
        appends_after_existing = self._journal().total_appends
        with self.assertRaises(IdempotencyConflictError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"),
                        plan.plan_id,
                        make_idem_key("k1"),
                        make_payload(account_id="acct-b1"),
                    ),
                    SagaBatchItem(
                        make_saga_id("b2"),
                        plan.plan_id,
                        make_idem_key("k-existing"),
                        make_payload(account_id="acct-b2"),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, appends_after_existing)

        other_plan = make_simple_plan("batch-other-plan")
        self.sut.register_saga_plan(other_plan)
        with self.assertRaises(IdempotencyConflictError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"),
                        plan.plan_id,
                        make_idem_key("k1"),
                        make_payload(account_id="acct-b1"),
                    ),
                    SagaBatchItem(
                        make_saga_id("existing"),
                        other_plan.plan_id,
                        make_idem_key("k-existing"),
                        make_payload(account_id="acct-existing"),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, appends_after_existing)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"),
                        plan.plan_id,
                        make_idem_key("k1"),
                        make_payload(account_id="acct-b1"),
                    ),
                    SagaBatchItem(
                        make_saga_id("existing"),
                        plan.plan_id,
                        make_idem_key("k-existing"),
                        make_payload(account_id="acct-existing", amount=999),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, appends_after_existing)

        with self.assertRaises(DuplicateSagaError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(
                        make_saga_id("b1"),
                        plan.plan_id,
                        make_idem_key("k1"),
                        make_payload(account_id="acct-b1"),
                    ),
                    SagaBatchItem(
                        make_saga_id("existing"),
                        plan.plan_id,
                        make_idem_key("k-new"),
                        make_payload(account_id="acct-b2"),
                    ),
                ]
            )
        self.assertIsNone(self.sut.saga_status(make_saga_id("b1")))
        self.assertEqual(self._journal().total_appends, appends_after_existing)

    def test_submit_saga_batch_rolls_back_on_journal_io_error(self) -> None:
        """Verify partial journal failure during submit_saga_batch raises CoordinatorIOException and rolls back state."""
        plan = make_simple_plan("batch-io-plan")
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(5, 5)

        items = [
            SagaBatchItem(
                make_saga_id("io1"), plan.plan_id, make_idem_key("kio1"), make_payload()
            ),
            SagaBatchItem(
                make_saga_id("io2"), plan.plan_id, make_idem_key("kio2"), make_payload()
            ),
        ]
        self._journal().fail_append_after = 1

        with self.assertRaises(CoordinatorIOException):
            self.sut.submit_saga_batch(items)

        self.assertIsNone(self.sut.saga_status(make_saga_id("io1")))
        self.assertIsNone(self.sut.saga_status(make_saga_id("io2")))
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(self.sut.queued_saga_ids(), ())

        self._journal().fail_append_after = None
        statuses = self.sut.submit_saga_batch(items)
        self.assertEqual(statuses, (SagaStatus.PENDING, SagaStatus.PENDING))

    def test_submit_saga_batch_respects_admission_limits_and_priorities(self) -> None:
        """Verify valid batch submission admits up to capacity, queues excess by priority, and preserves request order."""
        plan = make_simple_plan("batch-ok-plan")
        self.sut.register_saga_plan(plan)
        self.sut.configure_limits(1, 10)

        items = [
            SagaBatchItem(
                make_saga_id("s-high"),
                plan.plan_id,
                make_idem_key("kh"),
                make_payload(),
                priority=10,
            ),
            SagaBatchItem(
                make_saga_id("s-low"),
                plan.plan_id,
                make_idem_key("kl"),
                make_payload(),
                priority=1,
            ),
            SagaBatchItem(
                make_saga_id("s-mid"),
                plan.plan_id,
                make_idem_key("km"),
                make_payload(),
                priority=5,
            ),
        ]
        statuses = self.sut.submit_saga_batch(items)
        self.assertEqual(statuses, (SagaStatus.PENDING, SagaStatus.QUEUED, SagaStatus.QUEUED))
        self.assertEqual(self.sut.active_saga_ids(), (make_saga_id("s-high"),))
        self.assertEqual(
            self.sut.queued_saga_ids(), (make_saga_id("s-mid"), make_saga_id("s-low"))
        )
        started_events = [
            ev for ev in self._all_journal_events() if ev.kind == JournalEventKind.SAGA_STARTED
        ]
        self.assertEqual(len(started_events), 3)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T05:15:58Z
# LAST_CHANGED: 2026-11-19T05:14:44Z
# CHANGES:
# - [2026-11-19T04:59:47Z] [kind:new] [Lines: 4-321, 332-465, 467-502, 504-542, 544-575, 577-950, 955-1031, 1036-1052, 1075-1159, 1165-1290, 1297-1309, 1315, 1323-1463, 1466-1467, 1472, 1475, 1480, 1483, 1487-1546, 1548-1549, 1555-1581, 1583-1592, 1595-1596, 1599-1707, 1974-1981, 1983-1995, 1997-2009, 2011-2026, 2028-2043, 2045-2069, 2071-2077, 2079-2096, 2098, 2141-2158, 2160-2223, 2228] Delta: Author unit tests and @fake collaborators for SagaCoordinatorImpl covering limits, DAG validation, idempotency, forward waves, compensation, pivots, aborts, requeue, recovery, and atomic batches. | Why: Verify all SagaCoordinator and SagaCoordinatorImpl preconditions, postconditions, and invariants.
# - [2026-11-19T05:03:26Z] [kind:fix] [Lines: 951-954, 1032-1035, 1053-1074, 1160-1164, 1291-1296, 1310-1314, 1316-1322, 1464-1465, 1468-1471, 1481-1482, 1484-1486, 1582, 1593-1594, 1597-1598, 1708-1757, 1982, 1996, 2010, 2027, 2044, 2070, 2078, 2097, 2159, 2224-2227] Delta: Address all test_spec_qa findings: verify SAGA_STARTED/STEP_FAILED/SAGA_TERMINATED journal events, zero appends on invalid batches, COMPENSATED/FAILED terminal preconditions, exact retry bounds, extra_retries recovery, and multi-epoch recovery. | Why: Satisfy all test_spec_qa feedback items across start_saga, submit_saga_batch, abort_saga, step_saga, run_to_completion, requeue_failed_saga, and recover_saga.
# - [2026-11-19T05:06:18Z] [kind:fix] [Lines: 466, 503, 543, 576, 1547, 1550-1554] Delta: Track chronological journal event history in FakeAuditJournal so event slicing reflects newly appended events, and complete admitted sid_queued before starting sid_post_pivot_fail in test_requeue_failed_saga_preconditions. | Why: Fix both QA defects where out-of-order stream flattening and capacity occupation by admitted sid_queued caused false test failures.
# - [2026-11-19T05:08:20Z] [kind:fix] [Lines: 1473-1474, 1476-1479] Delta: Complete admitted sid_queued2 before starting sid_comp in test_abort_saga_preconditions_and_paths so an active slot is open for sid_comp. | Why: Resolve QA failure where sid_comp was queued because both active slots were occupied by sid_pivot and sid_queued2.
# - [2026-11-19T05:12:35Z] [kind:fix] [Lines: 322-331, 1758-1906, 1933-1973, 2099-2140] Delta: Add coverage tests for terminal/queued recovery, extend_lease timeouts and LeaseExpiredError during pre/post-pivot recovery, batch idempotency mismatches, no-compensable forward failure, and compensating terminal-seal retry. | Why: Resolve all 7 missing branch and boundary coverage findings from coverage auditor.
# - [2026-11-19T05:14:44Z] [kind:fix] [Lines: 1907-1932] Delta: Expect SagaStatus.FAILED when an expired RESERVE_STOCK lease with RELEASE_STOCK compensation fails release during pre-pivot recovery, and also test COMPENSATED when expired lease uses CompensationKind.NONE. | Why: Align expired lease pre-pivot recovery assertion with inventory_lock.release.expired and step_saga compensation failure semantics.
# COVERAGE_AUDIT: 2026-11-19T05:15:58Z
# QA_AUDIT: 2026-11-19T05:15:34Z
# TEST_REQ_AUDIT: 2026-11-19T05:15:06Z
# --- END AUTOFAB METADATA ---

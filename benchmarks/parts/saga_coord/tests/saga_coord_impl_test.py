"""Unit tests for SagaCoordinatorImpl."""

from __future__ import annotations

import unittest
from typing import Dict, List, Optional, Tuple, cast

from support.lib.lifecycle import LifecycleTestCase, fake

from benchmarks.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
    TerminalSagaError,
)
from benchmarks.parts.saga_coord.lib.inventory_lock import (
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
from benchmarks.parts.saga_coord.lib.ledger_vault import (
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
    SagaId,
    SagaPayload,
    SagaPlan,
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
from benchmarks.parts.saga_coord.lib import saga_coord_impl


def _default_payload() -> SagaPayload:
    return SagaPayload(
        account_id="acct-1",
        currency="USD",
        amount=50,
        sku="sku-1",
        quantity=2,
        ttl_ticks=30,
    )


def _standard_plan(plan_id: str = "order-plan", max_retries: int = 1) -> SagaPlan:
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
            SagaStepDef(
                step_id=StepId("s4_commit"),
                depends_on=(StepId("s2_reserve"), StepId("s3_capture")),
                action=StepKind.COMMIT_STOCK,
                compensation=CompensationKind.NONE,
                target_step=StepId("s2_reserve"),
            ),
        ),
        max_compensation_retries=max_retries,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit test suite for SagaCoordinatorImpl with fake collaborators."""

    target = saga_coord_impl.SagaCoordinatorImpl

    @fake(LedgerVault)
    class FakeLedgerVault:
        def __init__(self) -> None:
            self.balances: Dict[Tuple[str, str], int] = {("acct-1", "USD"): 500}
            self.holds: Dict[str, HoldRecord] = {}
            self.available: bool = True
            self.fail_release_count: int = 0

        def hold(
            self,
            hold_id: HoldId,
            account_id: AccountId,
            currency: CurrencyCode,
            amount: int,
        ) -> HoldRecord:
            if amount <= 0:
                raise InvalidAmountError("amount must be positive")
            if str(hold_id) in self.holds:
                raise DuplicateHoldError("duplicate hold")
            bal = self.balances.get((str(account_id), str(currency)), 0)
            if bal < amount:
                raise InsufficientFundsError("insufficient funds")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            self.balances[(str(account_id), str(currency))] = bal - amount
            rec = HoldRecord(hold_id, account_id, currency, amount, HoldStatus.HELD)
            self.holds[str(hold_id)] = rec
            return rec

        def capture(self, hold_id: HoldId) -> HoldRecord:
            rec = self.holds.get(str(hold_id))
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if rec.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            updated = HoldRecord(
                rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.CAPTURED
            )
            self.holds[str(hold_id)] = updated
            return updated

        def release(self, hold_id: HoldId) -> HoldRecord:
            rec = self.holds.get(str(hold_id))
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status == HoldStatus.EXPIRED:
                raise HoldExpiredError("hold expired")
            if rec.status != HoldStatus.HELD:
                raise InvalidHoldStateError("hold not held")
            if self.fail_release_count > 0:
                self.fail_release_count -= 1
                raise VaultUnavailableException("transient release fault")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            key = (str(rec.account_id), str(rec.currency))
            self.balances[key] = self.balances.get(key, 0) + rec.amount
            updated = HoldRecord(
                rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.RELEASED
            )
            self.holds[str(hold_id)] = updated
            return updated

        def refund(self, hold_id: HoldId) -> HoldRecord:
            rec = self.holds.get(str(hold_id))
            if rec is None:
                raise UnknownHoldError("unknown hold")
            if rec.status != HoldStatus.CAPTURED:
                raise InvalidHoldStateError("hold not captured")
            if not self.available:
                raise VaultUnavailableException("vault unavailable")
            key = (str(rec.account_id), str(rec.currency))
            self.balances[key] = self.balances.get(key, 0) + rec.amount
            updated = HoldRecord(
                rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.REFUNDED
            )
            self.holds[str(hold_id)] = updated
            return updated

        def available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
            return self.balances.get((str(account_id), str(currency)), 0)

        def hold_exists(self, hold_id: HoldId) -> bool:
            return str(hold_id) in self.holds

        def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
            rec = self.holds.get(str(hold_id))
            return rec.status if rec is not None else None

        def held_amount(self, hold_id: HoldId) -> int:
            rec = self.holds.get(str(hold_id))
            return rec.amount if rec is not None else 0

        def is_available(self) -> bool:
            return self.available

        def total_holds(self) -> int:
            return len(self.holds)

    @fake(InventoryLock)
    class FakeInventoryLock:
        def __init__(self) -> None:
            self.stock: Dict[str, int] = {"sku-1": 20}
            self.leases: Dict[str, LeaseRecord] = {}
            self.healthy: bool = True

        def reserve(
            self,
            lease_id: LeaseId,
            sku: SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> LeaseRecord:
            if quantity <= 0 or ttl_ticks <= 0:
                raise InvalidQuantityError("quantity and ttl must be positive")
            if str(lease_id) in self.leases:
                raise DuplicateLeaseError("duplicate lease")
            avail = self.stock.get(str(sku), 0)
            if avail < quantity:
                raise OutOfStockError("out of stock")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            self.stock[str(sku)] = avail - quantity
            rec = LeaseRecord(lease_id, sku, quantity, ttl_ticks, LeaseStatus.RESERVED)
            self.leases[str(lease_id)] = rec
            return rec

        def commit(self, lease_id: LeaseId) -> LeaseRecord:
            rec = self.leases.get(str(lease_id))
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            updated = LeaseRecord(
                rec.lease_id, rec.sku, rec.quantity, rec.ttl_ticks, LeaseStatus.COMMITTED
            )
            self.leases[str(lease_id)] = updated
            return updated

        def release(self, lease_id: LeaseId) -> LeaseRecord:
            rec = self.leases.get(str(lease_id))
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            self.stock[str(rec.sku)] = self.stock.get(str(rec.sku), 0) + rec.quantity
            updated = LeaseRecord(
                rec.lease_id, rec.sku, rec.quantity, rec.ttl_ticks, LeaseStatus.RELEASED
            )
            self.leases[str(lease_id)] = updated
            return updated

        def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
            if extra_ticks <= 0:
                raise InvalidQuantityError("extra_ticks must be positive")
            rec = self.leases.get(str(lease_id))
            if rec is None:
                raise UnknownLeaseError("unknown lease")
            if rec.status == LeaseStatus.EXPIRED:
                raise LeaseExpiredError("lease expired")
            if rec.status != LeaseStatus.RESERVED:
                raise InvalidLeaseStateError("lease not reserved")
            if not self.healthy:
                raise LockTimeoutException("lock timeout")
            updated = LeaseRecord(
                rec.lease_id,
                rec.sku,
                rec.quantity,
                rec.ttl_ticks + extra_ticks,
                rec.status,
            )
            self.leases[str(lease_id)] = updated
            return updated

        def available_stock(self, sku: SkuId) -> int:
            return self.stock.get(str(sku), 0)

        def lease_exists(self, lease_id: LeaseId) -> bool:
            return str(lease_id) in self.leases

        def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
            rec = self.leases.get(str(lease_id))
            return rec.status if rec is not None else None

        def lease_quantity(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(str(lease_id))
            return rec.quantity if rec is not None else 0

        def lease_ttl(self, lease_id: LeaseId) -> int:
            rec = self.leases.get(str(lease_id))
            return rec.ttl_ticks if rec is not None else 0

        def is_healthy(self) -> bool:
            return self.healthy

    @fake(AuditJournal)
    class FakeAuditJournal:
        def __init__(self) -> None:
            self.events: Dict[str, List[JournalEvent]] = {}
            self.terminal_sagas: set[str] = set()
            self.writable: bool = True
            self.fail_on_call: int = 0

        def append_event(
            self,
            saga_id: str,
            event_id: EventId,
            kind: JournalEventKind,
            step_id: str,
            detail: str,
        ) -> JournalEvent:
            if self.fail_on_call > 0:
                self.fail_on_call -= 1
                if self.fail_on_call == 0:
                    raise JournalIOException("injected journal write failure")
            if not self.writable:
                raise JournalIOException("journal not writable")
            existing = self.events.get(saga_id, [])
            for ev in existing:
                if ev.event_id == event_id:
                    return ev
            if saga_id in self.terminal_sagas:
                raise TerminalSagaError("saga already terminal")
            seq = len(existing) + 1
            ev = JournalEvent(event_id, saga_id, seq, kind, step_id, detail)
            self.events.setdefault(saga_id, []).append(ev)
            return ev

        def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
            if not self.writable:
                raise JournalIOException("journal not writable")
            return tuple(self.events.get(saga_id, []))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: EventId,
            detail: str,
        ) -> JournalEvent:
            if not self.writable:
                raise JournalIOException("journal not writable")
            existing = self.events.get(saga_id, [])
            for ev in existing:
                if ev.event_id == event_id:
                    return ev
            if saga_id in self.terminal_sagas:
                raise TerminalSagaError("saga already terminal")
            seq = len(existing) + 1
            ev = JournalEvent(
                event_id, saga_id, seq, JournalEventKind.SAGA_TERMINATED, "", detail
            )
            self.events.setdefault(saga_id, []).append(ev)
            self.terminal_sagas.add(saga_id)
            return ev

        def event_count(self, saga_id: str) -> int:
            return len(self.events.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self.terminal_sagas

        def event_exists(self, saga_id: str, event_id: EventId) -> bool:
            return any(ev.event_id == event_id for ev in self.events.get(saga_id, []))

        def is_writable(self) -> bool:
            return self.writable

    def test_happy_path_run_to_completion(self) -> None:
        """Verify multi-step saga completes forward execution and seals journal."""
        self.sut.register_saga_plan(_standard_plan())
        status = self.sut.start_saga(
            SagaId("saga-1"),
            PlanId("order-plan"),
            IdempotencyKey("idem-1"),
            _default_payload(),
        )
        self.assertEqual(status, SagaStatus.PENDING)
        final = self.sut.run_to_completion(SagaId("saga-1"))
        self.assertEqual(final, SagaStatus.COMPLETED)
        self.assertEqual(
            self.sut.completed_steps(SagaId("saga-1")),
            (
                StepId("s1_hold"),
                StepId("s2_reserve"),
                StepId("s3_capture"),
                StepId("s4_commit"),
            ),
        )
        self.assertEqual(self.sut.active_saga_ids(), ())
        vault = self.get_fake(LedgerVault)
        inv = self.get_fake(InventoryLock)
        journal = self.get_fake(AuditJournal)
        self.assertEqual(vault.available_balance(AccountId("acct-1"), CurrencyCode("USD")), 450)
        self.assertEqual(inv.available_stock(SkuId("sku-1")), 18)
        self.assertTrue(journal.is_terminal("saga-1"))

    def test_plan_validation_errors(self) -> None:
        """Verify duplicate plans, cycles, and invalid pairings raise contracted errors."""
        self.sut.register_saga_plan(_standard_plan())
        with self.assertRaises(DuplicatePlanError):
            self.sut.register_saga_plan(_standard_plan())

        cyclic = SagaPlan(
            plan_id=PlanId("cyclic"),
            steps=(
                SagaStepDef(StepId("a"), (StepId("b"),), StepKind.NOOP, CompensationKind.NONE),
                SagaStepDef(StepId("b"), (StepId("a"),), StepKind.NOOP, CompensationKind.NONE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(cyclic)

        bad_capture = SagaPlan(
            plan_id=PlanId("bad-cap"),
            steps=(
                SagaStepDef(
                    StepId("c1"),
                    (),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=StepId("missing"),
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(bad_capture)

    def test_compensation_on_out_of_stock_and_retry_budget(self) -> None:
        """Verify reverse-topological compensation and bounded retry exhaustion."""
        self.sut.register_saga_plan(_standard_plan(max_retries=1))
        inv = cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))
        inv.stock["sku-1"] = 1  # Force OutOfStockError on s2_reserve (qty=2)

        vault = cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))
        vault.fail_release_count = 1  # Succeeds within max_retries=1

        self.sut.start_saga(
            SagaId("saga-comp"),
            PlanId("order-plan"),
            IdempotencyKey("idem-comp"),
            _default_payload(),
        )
        final = self.sut.run_to_completion(SagaId("saga-comp"))
        self.assertEqual(final, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-comp")), (StepId("s1_hold"),))
        self.assertEqual(vault.available_balance(AccountId("acct-1"), CurrencyCode("USD")), 500)

        # Now exhaust retry budget
        vault.fail_release_count = 5
        self.sut.start_saga(
            SagaId("saga-fail"),
            PlanId("order-plan"),
            IdempotencyKey("idem-fail"),
            _default_payload(),
        )
        failed = self.sut.run_to_completion(SagaId("saga-fail"))
        self.assertEqual(failed, SagaStatus.FAILED)

    def test_idempotency_and_atomic_batch_rollback(self) -> None:
        """Verify idempotency deduplication, conflict errors, and atomic batch rollback."""
        self.sut.register_saga_plan(_standard_plan())
        payload = _default_payload()
        s1 = self.sut.start_saga(
            SagaId("s1"), PlanId("order-plan"), IdempotencyKey("k1"), payload
        )
        s1_dup = self.sut.start_saga(
            SagaId("s1"), PlanId("order-plan"), IdempotencyKey("k1"), payload
        )
        self.assertEqual(s1, s1_dup)

        with self.assertRaises(IdempotencyConflictError):
            self.sut.start_saga(
                SagaId("s2"), PlanId("order-plan"), IdempotencyKey("k1"), payload
            )

        with self.assertRaises(DuplicateSagaError):
            self.sut.start_saga(
                SagaId("s1"), PlanId("order-plan"), IdempotencyKey("k2"), payload
            )

        # Atomic batch rollback on invalid payload in second item
        bad_payload = SagaPayload("acct-1", "USD", -10, "sku-1", 1, 10)
        with self.assertRaises(InvalidPayloadError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("b1"), PlanId("order-plan"), IdempotencyKey("bk1"), payload),
                    SagaBatchItem(SagaId("b2"), PlanId("order-plan"), IdempotencyKey("bk2"), bad_payload),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("b1")))

        # Atomic batch rollback on JournalIOException on second item
        journal = cast(SagaCoordinatorImplTest.FakeAuditJournal, self.get_fake(AuditJournal))
        journal.fail_on_call = 2
        with self.assertRaises(CoordinatorIOException):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("b1"), PlanId("order-plan"), IdempotencyKey("bk1"), payload),
                    SagaBatchItem(SagaId("b2"), PlanId("order-plan"), IdempotencyKey("bk2"), payload),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("b1")))
        self.assertIsNone(self.sut.saga_status(SagaId("b2")))

    def test_recover_saga_and_terminal_guards(self) -> None:
        """Verify crash recovery from journal events and terminal step guards."""
        self.sut.register_saga_plan(_standard_plan())
        self.sut.start_saga(
            SagaId("saga-rec"),
            PlanId("order-plan"),
            IdempotencyKey("idem-rec"),
            _default_payload(),
        )
        self.sut.step_saga(SagaId("saga-rec"))
        status = self.sut.recover_saga(SagaId("saga-rec"))
        self.assertEqual(status, SagaStatus.COMPLETED)

        with self.assertRaises(SagaTerminalError):
            self.sut.step_saga(SagaId("saga-rec"))

        with self.assertRaises(UnknownSagaError):
            self.sut.recover_saga(SagaId("missing"))

        with self.assertRaises(UnknownPlanError):
            self.sut.start_saga(
                SagaId("sx"), PlanId("missing"), IdempotencyKey("kx"), _default_payload()
            )

        with self.assertRaises(InvalidBatchError):
            self.sut.submit_saga_batch([])

    def test_refund_after_capture_supersedes_hold_release(self) -> None:
        """Verify refunding a captured hold omits redundant release on the hold step."""
        plan = SagaPlan(
            plan_id=PlanId("cap-refund-plan"),
            steps=(
                SagaStepDef(StepId("s1_hold"), (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(
                    StepId("s2_capture"),
                    (StepId("s1_hold"),),
                    StepKind.CAPTURE_FUNDS,
                    CompensationKind.REFUND_HOLD,
                    target_step=StepId("s1_hold"),
                ),
                SagaStepDef(
                    StepId("s3_reserve"),
                    (StepId("s2_capture"),),
                    StepKind.RESERVE_STOCK,
                    CompensationKind.RELEASE_STOCK,
                ),
            ),
        )
        self.sut.register_saga_plan(plan)
        inv = cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))
        inv.stock["sku-1"] = 0
        self.sut.start_saga(
            SagaId("saga-refund"),
            PlanId("cap-refund-plan"),
            IdempotencyKey("idem-refund"),
            _default_payload(),
        )
        final = self.sut.run_to_completion(SagaId("saga-refund"))
        self.assertEqual(final, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("saga-refund")), (StepId("s2_capture"),))
        vault = cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))
        self.assertEqual(vault.available_balance(AccountId("acct-1"), CurrencyCode("USD")), 500)

    def test_renew_lease_wave_execution_and_recovery_extension(self) -> None:
        """Verify RENEW_LEASE validation, parallel wave partial failure rollback, and recovery lease extension."""
        # Invalid RENEW_LEASE after COMMIT_STOCK
        bad_renew = SagaPlan(
            plan_id=PlanId("bad-renew"),
            steps=(
                SagaStepDef(StepId("s1_res"), (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    StepId("s2_com"),
                    (StepId("s1_res"),),
                    StepKind.COMMIT_STOCK,
                    CompensationKind.NONE,
                    target_step=StepId("s1_res"),
                ),
                SagaStepDef(
                    StepId("s3_ren"),
                    (StepId("s2_com"),),
                    StepKind.RENEW_LEASE,
                    CompensationKind.NONE,
                    target_step=StepId("s1_res"),
                ),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(bad_renew)

        # Valid parallel wave + RENEW_LEASE
        wave_plan = SagaPlan(
            plan_id=PlanId("wave-plan"),
            steps=(
                SagaStepDef(StepId("a_hold"), (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(StepId("b_reserve"), (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(
                    StepId("c_renew"),
                    (StepId("a_hold"), StepId("b_reserve")),
                    StepKind.RENEW_LEASE,
                    CompensationKind.NONE,
                    target_step=StepId("b_reserve"),
                ),
            ),
        )
        self.sut.register_saga_plan(wave_plan)
        inv = cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))

        # Single step_saga executes entire first wave (a_hold + b_reserve)
        self.sut.start_saga(SagaId("sw1"), PlanId("wave-plan"), IdempotencyKey("kw1"), _default_payload())
        st = self.sut.step_saga(SagaId("sw1"))
        self.assertEqual(st, SagaStatus.RUNNING)
        self.assertEqual(self.sut.completed_steps(SagaId("sw1")), (StepId("a_hold"), StepId("b_reserve")))

        # Recovery extends uncommitted lease and finishes c_renew
        ttl_before = inv.lease_ttl(LeaseId("sw1:b_reserve"))
        rec_st = self.sut.recover_saga(SagaId("sw1"))
        self.assertEqual(rec_st, SagaStatus.COMPLETED)
        self.assertEqual(inv.lease_ttl(LeaseId("sw1:b_reserve")), ttl_before + 2 * _default_payload().ttl_ticks)

        # Partial wave failure: a_hold succeeds, b_reserve fails -> a_hold is compensated
        inv.stock["sku-1"] = 0
        self.sut.start_saga(SagaId("sw2"), PlanId("wave-plan"), IdempotencyKey("kw2"), _default_payload())
        fail_st = self.sut.step_saga(SagaId("sw2"))
        self.assertEqual(fail_st, SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.completed_steps(SagaId("sw2")), (StepId("a_hold"),))
        done_st = self.sut.run_to_completion(SagaId("sw2"))
        self.assertEqual(done_st, SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("sw2")), (StepId("a_hold"),))

    def test_pivot_step_abort_and_requeue_failed_saga(self) -> None:
        """Verify pivot validation, post-pivot forward retry without rollback, abort_saga, and requeue_failed_saga."""
        # Invalid: COMPENSATABLE after PIVOT
        bad_pivot_plan = SagaPlan(
            plan_id=PlanId("bad-pivot"),
            steps=(
                SagaStepDef(StepId("p1"), (), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(StepId("c1"), (StepId("p1"),), StepKind.NOOP, CompensationKind.NONE, role=StepRole.COMPENSATABLE),
            ),
        )
        with self.assertRaises(InvalidPlanError):
            self.sut.register_saga_plan(bad_pivot_plan)

        # Valid: COMPENSATABLE -> PIVOT -> RETRIABLE
        pivot_plan = SagaPlan(
            plan_id=PlanId("pivot-plan"),
            steps=(
                SagaStepDef(StepId("s1_hold"), (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(StepId("s2_pivot"), (StepId("s1_hold"),), StepKind.NOOP, CompensationKind.NONE, role=StepRole.PIVOT),
                SagaStepDef(StepId("s3_res"), (StepId("s2_pivot"),), StepKind.RESERVE_STOCK, CompensationKind.NONE, role=StepRole.RETRIABLE),
            ),
            max_compensation_retries=1,
        )
        self.sut.register_saga_plan(pivot_plan)
        self.sut.start_saga(SagaId("sp1"), PlanId("pivot-plan"), IdempotencyKey("kp1"), _default_payload())
        self.sut.step_saga(SagaId("sp1"))  # s1_hold
        self.sut.step_saga(SagaId("sp1"))  # s2_pivot (pivot reached!)

        with self.assertRaises(PivotReachedError):
            self.sut.abort_saga(SagaId("sp1"))

        # Post-pivot operational failure retries without compensating s1_hold, then fails when exhausted
        inv = cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))
        inv.healthy = False
        st_retry = self.sut.step_saga(SagaId("sp1"))
        self.assertEqual(st_retry, SagaStatus.RUNNING)
        st_fail = self.sut.step_saga(SagaId("sp1"))
        self.assertEqual(st_fail, SagaStatus.FAILED)
        self.assertEqual(self.sut.compensated_steps(SagaId("sp1")), ())

        # Requeueing post-pivot FAILED saga is forbidden
        with self.assertRaises(PivotReachedError):
            self.sut.requeue_failed_saga(SagaId("sp1"), 2)

        # Pre-pivot abort & failed-saga requeue
        inv.healthy = True
        self.sut.register_saga_plan(_standard_plan("pre-pivot-plan", max_retries=0))
        vault = cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))
        self.sut.start_saga(SagaId("sa1"), PlanId("pre-pivot-plan"), IdempotencyKey("ka1"), _default_payload())
        self.sut.step_saga(SagaId("sa1"))  # s1_hold
        self.assertEqual(self.sut.abort_saga(SagaId("sa1")), SagaStatus.COMPENSATING)
        vault.fail_release_count = 1
        self.assertEqual(self.sut.run_to_completion(SagaId("sa1")), SagaStatus.FAILED)
        self.assertEqual(self.sut.requeue_failed_saga(SagaId("sa1"), 1), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.run_to_completion(SagaId("sa1")), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(SagaId("sa1")), (StepId("s1_hold"),))

    def test_limits_priority_queue_per_step_overrides_and_batch_quota(self) -> None:
        """Verify configure_limits priority admission, per-step overrides, and aggregate batch quota rollback."""
        with self.assertRaises(InvalidSagaStateError):
            self.sut.configure_limits(0, 1)

        self.sut.configure_limits(max_active_sagas=1, max_per_account_sagas=2)
        plan = SagaPlan(
            plan_id=PlanId("override-plan"),
            steps=(
                SagaStepDef(StepId("s1_hold"), (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(StepId("s2_res"), (StepId("s1_hold"),), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(plan)

        p_override = SagaPayload(
            account_id="acct-1",
            currency="USD",
            amount=50,
            sku="sku-1",
            quantity=2,
            ttl_ticks=30,
            step_overrides=(
                StepResourceOverride(StepId("s1_hold"), "acct-1", "USD", 120, "sku-1", 1),
            ),
        )

        # Aggregate batch quota: 3 items for acct-1 exceeds max_per_account_sagas=2
        with self.assertRaises(QuotaExceededError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("bq1"), PlanId("override-plan"), IdempotencyKey("kbq1"), p_override, priority=1),
                    SagaBatchItem(SagaId("bq2"), PlanId("override-plan"), IdempotencyKey("kbq2"), _default_payload(), priority=5),
                    SagaBatchItem(SagaId("bq3"), PlanId("override-plan"), IdempotencyKey("kbq3"), _default_payload(), priority=2),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("bq1")))

        # Valid 2-item batch: priority=5 admitted (PENDING), priority=1 queued (QUEUED)
        statuses = self.sut.submit_saga_batch(
            [
                SagaBatchItem(SagaId("b_low"), PlanId("override-plan"), IdempotencyKey("kbl"), p_override, priority=1),
                SagaBatchItem(SagaId("b_high"), PlanId("override-plan"), IdempotencyKey("kbh"), _default_payload(), priority=5),
            ]
        )
        self.assertEqual(statuses, (SagaStatus.QUEUED, SagaStatus.PENDING))
        self.assertEqual(self.sut.queued_saga_ids(), (SagaId("b_low"),))

        with self.assertRaises(SagaQueuedError):
            self.sut.step_saga(SagaId("b_low"))

        # Completing b_high automatically admits b_low
        self.assertEqual(self.sut.run_to_completion(SagaId("b_high")), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.saga_status(SagaId("b_low")), SagaStatus.PENDING)
        self.assertEqual(self.sut.queued_saga_ids(), ())

        # Running b_low uses its 120 override amount (500 - 50 - 120 = 330)
        self.assertEqual(self.sut.run_to_completion(SagaId("b_low")), SagaStatus.COMPLETED)
        vault = cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))
        self.assertEqual(vault.available_balance(AccountId("acct-1"), CurrencyCode("USD")), 330)

    def test_cross_saga_dependencies_cascade_abort_and_serializable_locks(self) -> None:
        """Verify cross-saga dependency cycles, cascading abort propagation, and work-conserving SERIALIZABLE locks."""
        plan = SagaPlan(
            plan_id=PlanId("dep-plan"),
            steps=(
                SagaStepDef(StepId("s1_hold"), (), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
                SagaStepDef(StepId("s2_res"), (StepId("s1_hold"),), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
            ),
        )
        self.sut.register_saga_plan(plan)

        # Batch cycle detection
        with self.assertRaises(InvalidSagaDependencyError):
            self.sut.submit_saga_batch(
                [
                    SagaBatchItem(SagaId("c1"), PlanId("dep-plan"), IdempotencyKey("kc1"), _default_payload(), depends_on_sagas=(SagaId("c2"),)),
                    SagaBatchItem(SagaId("c2"), PlanId("dep-plan"), IdempotencyKey("kc2"), _default_payload(), depends_on_sagas=(SagaId("c1"),)),
                ]
            )
        self.assertIsNone(self.sut.saga_status(SagaId("c1")))

        # Work-conserving SERIALIZABLE scheduler:
        # s_ser (SERIALIZABLE) locks acct-1:USD and sku-1
        # s_conflict (priority=10, READ_COMMITTED, acct-1:USD/sku-1) stays QUEUED
        # s_other (priority=1, READ_COMMITTED, acct-2:USD/sku-2) skips s_conflict and is admitted!
        vault = cast(SagaCoordinatorImplTest.FakeLedgerVault, self.get_fake(LedgerVault))
        vault.balances[("acct-2", "USD")] = 500
        inv = cast(SagaCoordinatorImplTest.FakeInventoryLock, self.get_fake(InventoryLock))
        inv.stock["sku-2"] = 20

        p_other = SagaPayload("acct-2", "USD", 20, "sku-2", 1, 10)
        self.sut.start_saga(
            SagaId("s_ser"),
            PlanId("dep-plan"),
            IdempotencyKey("ks"),
            _default_payload(),
            priority=5,
            isolation=IsolationLevel.SERIALIZABLE,
        )
        self.assertIn("sku:sku-1", self.sut.locked_resources())
        st_conf = self.sut.start_saga(
            SagaId("s_conflict"),
            PlanId("dep-plan"),
            IdempotencyKey("kconf"),
            _default_payload(),
            priority=10,
        )
        st_other = self.sut.start_saga(
            SagaId("s_other"),
            PlanId("dep-plan"),
            IdempotencyKey("koth"),
            p_other,
            priority=1,
        )
        self.assertEqual(st_conf, SagaStatus.QUEUED)
        self.assertEqual(st_other, SagaStatus.PENDING)
        self.assertEqual(self.sut.run_to_completion(SagaId("s_other")), SagaStatus.COMPLETED)

        # Completing s_ser releases locks and admits s_conflict
        self.assertEqual(self.sut.run_to_completion(SagaId("s_ser")), SagaStatus.COMPLETED)
        self.assertEqual(self.sut.locked_resources(), ())
        self.assertEqual(self.sut.saga_status(SagaId("s_conflict")), SagaStatus.PENDING)

        # Cascading abort: child depends on s_conflict; aborting s_conflict cascades to child
        st_child = self.sut.start_saga(
            SagaId("s_child"),
            PlanId("dep-plan"),
            IdempotencyKey("kchild"),
            p_other,
            depends_on_sagas=(SagaId("s_conflict"),),
        )
        self.assertEqual(st_child, SagaStatus.QUEUED)
        self.assertEqual(self.sut.abort_saga(SagaId("s_conflict")), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(SagaId("s_child")), SagaStatus.COMPENSATED)

    def test_advance_tick_deadline_and_lease_expiration(self) -> None:
        """Verify advance_tick expires deadlines and uncommitted lease TTLs."""
        with self.assertRaises(InvalidTickError):
            self.sut.advance_tick(0)

        plan = SagaPlan(
            plan_id=PlanId("tick-plan"),
            steps=(
                SagaStepDef(StepId("s1_res"), (), StepKind.RESERVE_STOCK, CompensationKind.RELEASE_STOCK),
                SagaStepDef(StepId("s2_hold"), (StepId("s1_res"),), StepKind.HOLD_FUNDS, CompensationKind.RELEASE_HOLD),
            ),
        )
        self.sut.register_saga_plan(plan)

        with self.assertRaises(InvalidTickError):
            self.sut.start_saga(
                SagaId("bad-dl"),
                PlanId("tick-plan"),
                IdempotencyKey("kbdl"),
                _default_payload(),
                deadline_tick=0,
            )

        # Saga 1: lease ttl_ticks=30; Saga 2: deadline_tick=10
        self.sut.start_saga(SagaId("s_lease"), PlanId("tick-plan"), IdempotencyKey("ksl"), _default_payload())
        self.sut.step_saga(SagaId("s_lease"))  # reserves stock with ttl_ticks=30
        self.sut.start_saga(
            SagaId("s_dead"),
            PlanId("tick-plan"),
            IdempotencyKey("ksd"),
            _default_payload(),
            deadline_tick=10,
        )

        expired1 = self.sut.advance_tick(10)
        self.assertEqual(self.sut.current_tick(), 10)
        self.assertEqual(expired1, (SagaId("s_dead"),))
        self.assertEqual(self.sut.saga_status(SagaId("s_dead")), SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.saga_status(SagaId("s_lease")), SagaStatus.RUNNING)

        expired2 = self.sut.advance_tick(20)
        self.assertEqual(self.sut.current_tick(), 30)
        self.assertEqual(expired2, (SagaId("s_lease"),))
        self.assertEqual(self.sut.saga_status(SagaId("s_lease")), SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.run_to_completion(SagaId("s_lease")), SagaStatus.COMPENSATED)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

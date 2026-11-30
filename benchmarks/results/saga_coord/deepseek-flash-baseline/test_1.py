from __future__ import annotations

import unittest
from typing import Dict, List, Optional, Sequence, Tuple

from support.lib.lifecycle import LifecycleTestCase, fake

from saga_coord_deepseek_flash_2.parts.saga_coord.lib import (
    audit_journal,
    inventory_lock,
    ledger_vault,
    saga_coord,
    saga_coord_impl,
)


_JOURNAL_WRITABLE = True
_VAULT_RELEASE_FAILS = False
_LOCK_EXTEND_FAILS = False
_LOCK_EXTEND_ATTEMPTS = 0


def _restore_journal() -> None:
    global _JOURNAL_WRITABLE
    _JOURNAL_WRITABLE = True


def _restore_vault_release() -> None:
    global _VAULT_RELEASE_FAILS
    _VAULT_RELEASE_FAILS = False


def _restore_lock_extend() -> None:
    global _LOCK_EXTEND_FAILS
    _LOCK_EXTEND_FAILS = False


def _reset_lock_extend_attempts() -> None:
    global _LOCK_EXTEND_ATTEMPTS
    _LOCK_EXTEND_ATTEMPTS = 0


def saga_id(value: str) -> saga_coord.SagaId:
    return saga_coord.SagaId(value)


def plan_id(value: str) -> saga_coord.PlanId:
    return saga_coord.PlanId(value)


def step_id(value: str) -> saga_coord.StepId:
    return saga_coord.StepId(value)


def idempotency_key(value: str) -> saga_coord.IdempotencyKey:
    return saga_coord.IdempotencyKey(value)


def make_step(
    name: str,
    action: saga_coord.StepKind,
    compensation: saga_coord.CompensationKind,
    depends_on: Tuple[str, ...] = (),
    target: Optional[str] = None,
    role: saga_coord.StepRole = saga_coord.StepRole.COMPENSATABLE,
) -> saga_coord.SagaStepDef:
    return saga_coord.SagaStepDef(
        step_id(name),
        tuple(step_id(value) for value in depends_on),
        action,
        compensation,
        None if target is None else step_id(target),
        role,
    )


def make_payload(
    account_id: str = "acct-1",
    currency: str = "USD",
    amount: int = 10,
    sku: str = "sku-1",
    quantity: int = 1,
    ttl_ticks: int = 5,
    step_overrides: Tuple[saga_coord.StepResourceOverride, ...] = (),
) -> saga_coord.SagaPayload:
    return saga_coord.SagaPayload(
        account_id,
        currency,
        amount,
        sku,
        quantity,
        ttl_ticks,
        step_overrides,
    )


NOOP = saga_coord.StepKind.NOOP
HOLD = saga_coord.StepKind.HOLD_FUNDS
CAPTURE = saga_coord.StepKind.CAPTURE_FUNDS
RESERVE = saga_coord.StepKind.RESERVE_STOCK
RENEW = saga_coord.StepKind.RENEW_LEASE
COMMIT = saga_coord.StepKind.COMMIT_STOCK

RELEASE_HOLD = saga_coord.CompensationKind.RELEASE_HOLD
REFUND_HOLD = saga_coord.CompensationKind.REFUND_HOLD
RELEASE_STOCK = saga_coord.CompensationKind.RELEASE_STOCK
NONE = saga_coord.CompensationKind.NONE

COMPENSATABLE = saga_coord.StepRole.COMPENSATABLE
PIVOT = saga_coord.StepRole.PIVOT
RETRIABLE = saga_coord.StepRole.RETRIABLE


def noop_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(plan_id(name), (make_step("a", NOOP, NONE),))


def noop_chain_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", NOOP, NONE),
            make_step("b", NOOP, NONE, depends_on=("a",)),
        ),
    )


def hold_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (make_step("a", HOLD, RELEASE_HOLD),),
    )


def reserve_chain_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", RESERVE, RELEASE_STOCK),
            make_step("b", NOOP, NONE, depends_on=("a",)),
        ),
    )


def hold_reserve_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", HOLD, RELEASE_HOLD),
            make_step("b", RESERVE, RELEASE_STOCK, depends_on=("a",)),
        ),
    )


def hold_capture_reserve_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", HOLD, RELEASE_HOLD),
            make_step("b", CAPTURE, REFUND_HOLD, depends_on=("a",), target="a"),
            make_step("c", RESERVE, RELEASE_STOCK, depends_on=("b",)),
        ),
    )


def pivot_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", RESERVE, RELEASE_STOCK),
            make_step("b", COMMIT, NONE, depends_on=("a",), target="a", role=PIVOT),
            make_step("c", NOOP, NONE, depends_on=("b",), role=RETRIABLE),
        ),
    )


def retriable_plan(name: str = "noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        plan_id(name),
        (
            make_step("a", HOLD, RELEASE_HOLD),
            make_step("b1", RESERVE, RELEASE_STOCK, depends_on=("a",)),
            make_step("b2", RESERVE, RELEASE_STOCK, depends_on=("a",)),
            make_step("c", COMMIT, NONE, depends_on=("b1",), target="b1", role=PIVOT),
            make_step("d", RENEW, NONE, depends_on=("c", "b2"), target="b2", role=RETRIABLE),
        ),
        1,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit tests for the distributed saga coordinator implementation."""

    target = saga_coord_impl.SagaCoordinatorImpl

    @fake(audit_journal.AuditJournal)
    class FakeAuditJournal:
        tier = "system"

        def __init__(self) -> None:
            self._events: Dict[str, List[audit_journal.JournalEvent]] = {}
            self._terminals: set[str] = set()

        def _find(self, saga: str, event: audit_journal.EventId) -> Optional[audit_journal.JournalEvent]:
            for recorded in self._events.get(saga, []):
                if recorded.event_id == event:
                    return recorded
            return None

        def _record(
            self,
            saga: str,
            event_id: audit_journal.EventId,
            kind: audit_journal.JournalEventKind,
            step: str,
            detail: str,
        ) -> audit_journal.JournalEvent:
            events = self._events.setdefault(saga, [])
            event = audit_journal.JournalEvent(event_id, saga, len(events) + 1, kind, step, detail)
            events.append(event)
            return event

        def append_event(
            self,
            saga_id: str,
            event_id: audit_journal.EventId,
            kind: audit_journal.JournalEventKind,
            step_id: str,
            detail: str,
        ) -> audit_journal.JournalEvent:
            if not _JOURNAL_WRITABLE:
                raise audit_journal.JournalIOException()
            existing = self._find(saga_id, event_id)
            if existing is not None:
                return existing
            if saga_id in self._terminals:
                raise audit_journal.TerminalSagaError()
            return self._record(saga_id, event_id, kind, step_id, detail)

        def read_saga_events(self, saga_id: str) -> Tuple[audit_journal.JournalEvent, ...]:
            if not _JOURNAL_WRITABLE:
                raise audit_journal.JournalIOException()
            return tuple(self._events.get(saga_id, []))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: audit_journal.EventId,
            detail: str,
        ) -> audit_journal.JournalEvent:
            if not _JOURNAL_WRITABLE:
                raise audit_journal.JournalIOException()
            existing = self._find(saga_id, event_id)
            if existing is not None:
                return existing
            if saga_id in self._terminals:
                raise audit_journal.TerminalSagaError()
            event = self._record(
                saga_id,
                event_id,
                audit_journal.JournalEventKind.SAGA_TERMINATED,
                "",
                detail,
            )
            self._terminals.add(saga_id)
            return event

        def event_count(self, saga_id: str) -> int:
            return len(self._events.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self._terminals

        def event_exists(self, saga_id: str, event_id: audit_journal.EventId) -> bool:
            return self._find(saga_id, event_id) is not None

        def is_writable(self) -> bool:
            return _JOURNAL_WRITABLE

    @fake(ledger_vault.LedgerVault)
    class FakeLedgerVault:
        tier = "system"

        def __init__(self) -> None:
            self._balances: Dict[Tuple[str, str], int] = {}
            self._holds: Dict[ledger_vault.HoldId, ledger_vault.HoldRecord] = {}

        def _balance(self, account: ledger_vault.AccountId, currency: ledger_vault.CurrencyCode) -> int:
            return self._balances.get((str(account), str(currency)), 1000)

        def hold(
            self,
            hold_id: ledger_vault.HoldId,
            account_id: ledger_vault.AccountId,
            currency: ledger_vault.CurrencyCode,
            amount: int,
        ) -> ledger_vault.HoldRecord:
            if not self.is_available():
                raise ledger_vault.VaultUnavailableException()
            if amount <= 0:
                raise ledger_vault.InvalidAmountError()
            if hold_id in self._holds:
                raise ledger_vault.DuplicateHoldError()
            available = self._balance(account_id, currency)
            if available < amount:
                raise ledger_vault.InsufficientFundsError()
            self._balances[(str(account_id), str(currency))] = available - amount
            record = ledger_vault.HoldRecord(
                hold_id,
                account_id,
                currency,
                amount,
                ledger_vault.HoldStatus.HELD,
            )
            self._holds[hold_id] = record
            return record

        def _require(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            record = self._holds.get(hold_id)
            if record is None:
                raise ledger_vault.UnknownHoldError()
            if record.status == ledger_vault.HoldStatus.EXPIRED:
                raise ledger_vault.HoldExpiredError()
            return record

        def capture(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            if not self.is_available():
                raise ledger_vault.VaultUnavailableException()
            record = self._require(hold_id)
            if record.status != ledger_vault.HoldStatus.HELD:
                raise ledger_vault.InvalidHoldStateError()
            updated = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.CAPTURED,
            )
            self._holds[hold_id] = updated
            return updated

        def release(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            if not self.is_available():
                raise ledger_vault.VaultUnavailableException()
            if _VAULT_RELEASE_FAILS:
                raise ledger_vault.VaultUnavailableException()
            record = self._require(hold_id)
            if record.status != ledger_vault.HoldStatus.HELD:
                raise ledger_vault.InvalidHoldStateError()
            self._balances[(str(record.account_id), str(record.currency))] = (
                self._balance(record.account_id, record.currency) + record.amount
            )
            updated = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.RELEASED,
            )
            self._holds[hold_id] = updated
            return updated

        def refund(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            if not self.is_available():
                raise ledger_vault.VaultUnavailableException()
            if _VAULT_RELEASE_FAILS:
                raise ledger_vault.VaultUnavailableException()
            record = self._require(hold_id)
            if record.status != ledger_vault.HoldStatus.CAPTURED:
                raise ledger_vault.InvalidHoldStateError()
            self._balances[(str(record.account_id), str(record.currency))] = (
                self._balance(record.account_id, record.currency) + record.amount
            )
            updated = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.REFUNDED,
            )
            self._holds[hold_id] = updated
            return updated

        def available_balance(self, account_id: ledger_vault.AccountId, currency: ledger_vault.CurrencyCode) -> int:
            return self._balance(account_id, currency)

        def hold_exists(self, hold_id: ledger_vault.HoldId) -> bool:
            return hold_id in self._holds

        def hold_status(self, hold_id: ledger_vault.HoldId) -> Optional[ledger_vault.HoldStatus]:
            record = self._holds.get(hold_id)
            if record is None:
                return None
            return record.status

        def held_amount(self, hold_id: ledger_vault.HoldId) -> int:
            record = self._holds.get(hold_id)
            if record is None:
                return 0
            return record.amount

        def is_available(self) -> bool:
            return True

        def total_holds(self) -> int:
            return len(self._holds)

    @fake(inventory_lock.InventoryLock)
    class FakeInventoryLock:
        tier = "system"

        def __init__(self) -> None:
            self._stock: Dict[str, int] = {}
            self._leases: Dict[inventory_lock.LeaseId, inventory_lock.LeaseRecord] = {}

        def _available(self, sku: inventory_lock.SkuId) -> int:
            return self._stock.get(str(sku), 1000)

        def reserve(
            self,
            lease_id: inventory_lock.LeaseId,
            sku: inventory_lock.SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> inventory_lock.LeaseRecord:
            if not self.is_healthy():
                raise inventory_lock.LockTimeoutException()
            if quantity <= 0 or ttl_ticks <= 0:
                raise inventory_lock.InvalidQuantityError()
            if lease_id in self._leases:
                raise inventory_lock.DuplicateLeaseError()
            available = self._available(sku)
            if available < quantity:
                raise inventory_lock.OutOfStockError()
            self._stock[str(sku)] = available - quantity
            record = inventory_lock.LeaseRecord(
                lease_id,
                sku,
                quantity,
                ttl_ticks,
                inventory_lock.LeaseStatus.RESERVED,
            )
            self._leases[lease_id] = record
            return record

        def _require(self, lease_id: inventory_lock.LeaseId) -> inventory_lock.LeaseRecord:
            record = self._leases.get(lease_id)
            if record is None:
                raise inventory_lock.UnknownLeaseError()
            if record.status == inventory_lock.LeaseStatus.EXPIRED:
                raise inventory_lock.LeaseExpiredError()
            return record

        def commit(self, lease_id: inventory_lock.LeaseId) -> inventory_lock.LeaseRecord:
            if not self.is_healthy():
                raise inventory_lock.LockTimeoutException()
            record = self._require(lease_id)
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError()
            updated = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks,
                inventory_lock.LeaseStatus.COMMITTED,
            )
            self._leases[lease_id] = updated
            return updated

        def release(self, lease_id: inventory_lock.LeaseId) -> inventory_lock.LeaseRecord:
            if not self.is_healthy():
                raise inventory_lock.LockTimeoutException()
            record = self._require(lease_id)
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError()
            self._stock[str(record.sku)] = self._available(record.sku) + record.quantity
            updated = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks,
                inventory_lock.LeaseStatus.RELEASED,
            )
            self._leases[lease_id] = updated
            return updated

        def extend_lease(self, lease_id: inventory_lock.LeaseId, extra_ticks: int) -> inventory_lock.LeaseRecord:
            global _LOCK_EXTEND_ATTEMPTS
            _LOCK_EXTEND_ATTEMPTS += 1
            if not self.is_healthy():
                raise inventory_lock.LockTimeoutException()
            if extra_ticks <= 0:
                raise inventory_lock.InvalidQuantityError()
            if _LOCK_EXTEND_FAILS:
                raise inventory_lock.LockTimeoutException()
            record = self._require(lease_id)
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError()
            updated = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks + extra_ticks,
                record.status,
            )
            self._leases[lease_id] = updated
            return updated

        def available_stock(self, sku: inventory_lock.SkuId) -> int:
            return self._available(sku)

        def lease_exists(self, lease_id: inventory_lock.LeaseId) -> bool:
            return lease_id in self._leases

        def lease_status(self, lease_id: inventory_lock.LeaseId) -> Optional[inventory_lock.LeaseStatus]:
            record = self._leases.get(lease_id)
            if record is None:
                return None
            return record.status

        def lease_quantity(self, lease_id: inventory_lock.LeaseId) -> int:
            record = self._leases.get(lease_id)
            if record is None:
                return 0
            return record.quantity

        def lease_ttl(self, lease_id: inventory_lock.LeaseId) -> int:
            record = self._leases.get(lease_id)
            if record is None:
                return 0
            return record.ttl_ticks

        def is_healthy(self) -> bool:
            return True

    def _journal(self) -> audit_journal.AuditJournal:
        return self.get_fake(audit_journal.AuditJournal)

    def _vault(self) -> ledger_vault.LedgerVault:
        return self.get_fake(ledger_vault.LedgerVault)

    def _lock(self) -> inventory_lock.InventoryLock:
        return self.get_fake(inventory_lock.InventoryLock)

    def _events(self, saga: str) -> Tuple[audit_journal.JournalEvent, ...]:
        return self._journal().read_saga_events(saga)

    def _fail_journal(self) -> None:
        global _JOURNAL_WRITABLE
        _JOURNAL_WRITABLE = False
        self.addCleanup(_restore_journal)

    def _fail_vault_release(self) -> None:
        global _VAULT_RELEASE_FAILS
        _VAULT_RELEASE_FAILS = True
        self.addCleanup(_restore_vault_release)

    def _fail_lock_extend(self) -> None:
        global _LOCK_EXTEND_FAILS
        _LOCK_EXTEND_FAILS = True
        self.addCleanup(_restore_lock_extend)

    def _register(self, plan: saga_coord.SagaPlan) -> None:
        self.sut.register_saga_plan(plan)

    def _start(
        self,
        saga: str,
        plan: str = "noop",
        key: Optional[str] = None,
        payload: Optional[saga_coord.SagaPayload] = None,
        priority: int = 0,
        depends_on: Tuple[str, ...] = (),
        isolation: saga_coord.IsolationLevel = saga_coord.IsolationLevel.READ_COMMITTED,
        deadline_tick: Optional[int] = None,
    ) -> saga_coord.SagaStatus:
        return self.sut.start_saga(
            saga_id(saga),
            plan_id(plan),
            idempotency_key(saga if key is None else key),
            payload if payload is not None else make_payload(),
            priority,
            tuple(saga_id(dep) for dep in depends_on),
            isolation,
            deadline_tick,
        )

    def test_configure_limits_rejects_non_positive(self) -> None:
        """Verify configuring a non-positive admission limit is rejected."""
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self.sut.configure_limits(0, 10)
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self.sut.configure_limits(10, 0)

    def test_configure_limits_admits_queued_saga(self) -> None:
        """Verify raising admission capacity admits previously queued sagas."""
        self._register(noop_plan())
        self.sut.configure_limits(1, 10)
        self._start("s1")
        self.assertEqual(self._start("s2"), saga_coord.SagaStatus.QUEUED)
        self.sut.configure_limits(2, 10)
        self.assertEqual(self.sut.saga_status(saga_id("s2")), saga_coord.SagaStatus.PENDING)

    def test_register_saga_plan_rejects_duplicate(self) -> None:
        """Verify duplicate plan registration is rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.DuplicatePlanError):
            self._register(noop_plan())

    def test_register_saga_plan_rejects_empty_and_negative_retries(self) -> None:
        """Verify plans with no steps or a negative retry budget are rejected."""
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(saga_coord.SagaPlan(plan_id("empty"), (), 1))
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(saga_coord.SagaPlan(plan_id("negative"), (make_step("a", NOOP, NONE),), -1))

    def test_register_saga_plan_rejects_duplicate_step_ids(self) -> None:
        """Verify plans containing duplicate step identifiers are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("duplicate-steps"),
            (make_step("a", NOOP, NONE), make_step("a", NOOP, NONE)),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_rejects_unknown_dependency(self) -> None:
        """Verify plans depending on unregistered steps are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("unknown-dep"),
            (make_step("a", NOOP, NONE, depends_on=("missing",)),),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_rejects_cycle(self) -> None:
        """Verify cyclic dependency graphs are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("cyclic"),
            (
                make_step("a", NOOP, NONE, depends_on=("b",)),
                make_step("b", NOOP, NONE, depends_on=("a",)),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_rejects_invalid_pairing(self) -> None:
        """Verify invalid forward and compensation action pairings are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("bad-pairing"),
            (make_step("a", HOLD, NONE),),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_rejects_compensatable_after_pivot(self) -> None:
        """Verify compensatable steps placed after a pivot are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("late-compensatable"),
            (
                make_step("a", RESERVE, RELEASE_STOCK),
                make_step("b", COMMIT, NONE, depends_on=("a",), target="a", role=PIVOT),
                make_step("c", NOOP, NONE, depends_on=("b",)),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_rejects_multiple_pivots_on_path(self) -> None:
        """Verify two pivot steps lying on one dependency path are rejected."""
        plan = saga_coord.SagaPlan(
            plan_id("two-pivots"),
            (
                make_step("a", NOOP, NONE, role=PIVOT),
                make_step("b", NOOP, NONE, depends_on=("a",), role=PIVOT),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_saga_plan_records_valid_plan(self) -> None:
        """Verify registering a valid plan makes it discoverable."""
        self._register(noop_plan())
        self.assertTrue(self.sut.plan_exists(plan_id("noop")))
        self.assertFalse(self.sut.plan_exists(plan_id("missing")))

    def test_start_saga_rejects_unknown_plan(self) -> None:
        """Verify starting a saga with an unregistered plan is rejected."""
        with self.assertRaises(saga_coord.UnknownPlanError):
            self._start("s1", plan="missing")

    def test_start_saga_rejects_invalid_payload(self) -> None:
        """Verify payloads with empty identifiers or non-positive numbers are rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("s1", payload=make_payload(account_id=""))
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("s2", payload=make_payload(amount=0))
        duplicate_overrides = (
            saga_coord.StepResourceOverride(step_id("a"), "acct-1", "USD", 10, "sku-1", 1),
            saga_coord.StepResourceOverride(step_id("a"), "acct-1", "USD", 10, "sku-1", 1),
        )
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("s3", payload=make_payload(step_overrides=duplicate_overrides))

    def test_start_saga_is_idempotent_for_identical_request(self) -> None:
        """Verify an identical idempotent request returns the existing status."""
        self._register(noop_plan())
        first = self._start("s1")
        second = self._start("s1")
        self.assertEqual(first, second)
        self.assertEqual(self.sut.active_saga_ids(), (saga_id("s1"),))

    def test_start_saga_rejects_idempotency_conflict(self) -> None:
        """Verify reusing an idempotency key for a different saga is rejected."""
        self._register(noop_plan())
        self._start("s1", key="shared")
        with self.assertRaises(saga_coord.IdempotencyConflictError):
            self._start("s2", key="shared")

    def test_start_saga_rejects_duplicate_saga(self) -> None:
        """Verify reusing a saga identifier with a different idempotency key is rejected."""
        self._register(noop_plan())
        self._start("s1", key="first")
        with self.assertRaises(saga_coord.DuplicateSagaError):
            self._start("s1", key="second")

    def test_start_saga_rejects_invalid_dependency(self) -> None:
        """Verify unknown and self-referential saga dependencies are rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self._start("s1", depends_on=("missing",))
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self._start("s1", depends_on=("s1",))

    def test_start_saga_rejects_invalid_deadline(self) -> None:
        """Verify a deadline at or before the current tick is rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.InvalidTickError):
            self._start("s1", deadline_tick=0)

    def test_start_saga_rejects_quota_exceeded(self) -> None:
        """Verify per-account concurrency quotas are enforced."""
        self._register(noop_plan())
        self.sut.configure_limits(10, 1)
        self._start("s1")
        with self.assertRaises(saga_coord.QuotaExceededError):
            self._start("s2")

    def test_start_saga_queues_when_capacity_full(self) -> None:
        """Verify sagas are queued when active capacity is exhausted."""
        self._register(noop_plan())
        self.sut.configure_limits(1, 10)
        self.assertEqual(self._start("s1"), saga_coord.SagaStatus.PENDING)
        self.assertEqual(self._start("s2"), saga_coord.SagaStatus.QUEUED)
        self.assertEqual(self.sut.active_saga_ids(), (saga_id("s1"),))
        self.assertEqual(self.sut.queued_saga_ids(), (saga_id("s2"),))

    def test_start_saga_journal_failure_retains_no_state(self) -> None:
        """Verify journal persistence failure leaves no registered saga behind."""
        self._register(noop_plan())
        self._fail_journal()
        with self.assertRaises(saga_coord.CoordinatorIOException):
            self._start("s1")
        self.assertIsNone(self.sut.saga_status(saga_id("s1")))
        self.assertEqual(self.sut.active_saga_ids(), ())

    def test_start_saga_locks_serializable_resources(self) -> None:
        """Verify serializable sagas lock resources and exclude overlapping peers."""
        self._register(noop_plan())
        self.sut.configure_limits(10, 10)
        serializable = saga_coord.IsolationLevel.SERIALIZABLE
        self.assertEqual(self._start("s1", isolation=serializable), saga_coord.SagaStatus.PENDING)
        resources = self.sut.locked_resources()
        self.assertEqual(len(resources), 2)
        self.assertEqual(resources, tuple(sorted(resources)))
        self.assertEqual(self._start("s2", isolation=serializable), saga_coord.SagaStatus.QUEUED)
        self.assertEqual(self._start("s3"), saga_coord.SagaStatus.PENDING)

    def test_start_saga_records_started_event(self) -> None:
        """Verify starting a saga appends a saga-started journal event."""
        self._register(noop_plan())
        self._start("s1")
        kinds = [event.kind for event in self._events("s1")]
        self.assertEqual(kinds[0], audit_journal.JournalEventKind.SAGA_STARTED)

    def test_step_saga_rejects_unknown_queued_and_terminal(self) -> None:
        """Verify stepping unknown, queued, or terminal sagas raises the contracted errors."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.step_saga(saga_id("missing"))
        self.sut.configure_limits(1, 10)
        self._start("s1")
        self._start("s2")
        with self.assertRaises(saga_coord.SagaQueuedError):
            self.sut.step_saga(saga_id("s2"))
        self.sut.run_to_completion(saga_id("s1"))
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.step_saga(saga_id("s1"))

    def test_step_saga_executes_forward_wave_and_completes(self) -> None:
        """Verify forward waves dispatch collaborators and complete the saga."""
        self._register(hold_reserve_plan())
        self._start("s1")
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.RUNNING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(
            self.sut.completed_steps(saga_id("s1")),
            (step_id("a"), step_id("b")),
        )
        self.assertEqual(self._vault().available_balance(
            ledger_vault.AccountId("acct-1"),
            ledger_vault.CurrencyCode("USD"),
        ), 990)
        self.assertEqual(self._lock().available_stock(inventory_lock.SkuId("sku-1")), 999)

    def test_step_saga_applies_step_override(self) -> None:
        """Verify a per-step resource override replaces the default payload binding."""
        self._register(hold_plan())
        override = saga_coord.StepResourceOverride(step_id("a"), "acct-2", "USD", 3, "sku-2", 1)
        payload = make_payload(step_overrides=(override,))
        self._start("s1", payload=payload)
        self.assertEqual(self.sut.run_to_completion(saga_id("s1")), saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(self._vault().available_balance(
            ledger_vault.AccountId("acct-2"),
            ledger_vault.CurrencyCode("USD"),
        ), 997)

    def test_step_saga_enters_compensating_on_pre_pivot_failure(self) -> None:
        """Verify a pre-pivot step failure enters compensation and releases resources."""
        self._register(hold_reserve_plan())
        payload = make_payload(quantity=5000)
        self._start("s1", payload=payload)
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(saga_id("s1")), (step_id("a"),))
        self.assertEqual(self._vault().available_balance(
            ledger_vault.AccountId("acct-1"),
            ledger_vault.CurrencyCode("USD"),
        ), 1000)

    def test_step_saga_omits_superseded_release_compensation(self) -> None:
        """Verify release compensation is skipped once a capture supersedes it."""
        self._register(hold_capture_reserve_plan())
        payload = make_payload(quantity=5000)
        self._start("s1", payload=payload)
        self.sut.step_saga(saga_id("s1"))
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(saga_id("s1")), (step_id("b"),))
        self.assertEqual(self._vault().available_balance(
            ledger_vault.AccountId("acct-1"),
            ledger_vault.CurrencyCode("USD"),
        ), 1000)

    def test_step_saga_compensation_failure_seals_failed(self) -> None:
        """Verify exhausting compensation retries seals the saga as failed."""
        self._register(hold_reserve_plan())
        payload = make_payload(quantity=5000)
        self._start("s1", payload=payload)
        self.sut.step_saga(saga_id("s1"))
        self.sut.step_saga(saga_id("s1"))
        self._fail_vault_release()
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.FAILED)
        self.assertTrue(self._journal().is_terminal("s1"))
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self._start("s2", depends_on=("s1",))

    def test_step_saga_retriable_post_pivot_failure_retries_then_fails(self) -> None:
        """Verify a post-pivot retriable failure is retried before sealing failed."""
        self._register(retriable_plan())
        self._start("s1")
        self._fail_lock_extend()
        _reset_lock_extend_attempts()
        self.assertEqual(self.sut.run_to_completion(saga_id("s1")), saga_coord.SagaStatus.FAILED)
        self.assertNotIn(step_id("d"), self.sut.completed_steps(saga_id("s1")))
        self.assertEqual(_LOCK_EXTEND_ATTEMPTS, 2)

    def test_run_to_completion_drives_to_completed(self) -> None:
        """Verify run_to_completion drives a saga to a sealed completed status."""
        self._register(noop_chain_plan())
        self._start("s1")
        self.assertEqual(self.sut.run_to_completion(saga_id("s1")), saga_coord.SagaStatus.COMPLETED)
        self.assertTrue(self._journal().is_terminal("s1"))

    def test_run_to_completion_rejects_queued_and_terminal(self) -> None:
        """Verify run_to_completion rejects unknown, queued, and terminal sagas."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.run_to_completion(saga_id("missing"))
        self.sut.configure_limits(1, 10)
        self._start("s1")
        self._start("s2")
        with self.assertRaises(saga_coord.SagaQueuedError):
            self.sut.run_to_completion(saga_id("s2"))
        self.sut.run_to_completion(saga_id("s1"))
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.run_to_completion(saga_id("s1"))

    def test_abort_saga_queued_transitions_to_compensated(self) -> None:
        """Verify aborting a queued saga seals it directly as compensated."""
        self._register(noop_plan())
        self.sut.configure_limits(1, 10)
        self._start("s1")
        self._start("s2")
        self.assertEqual(self.sut.abort_saga(saga_id("s2")), saga_coord.SagaStatus.COMPENSATED)
        self.assertTrue(self._journal().is_terminal("s2"))

    def test_abort_saga_active_triggers_compensation(self) -> None:
        """Verify aborting an active pre-pivot saga triggers reverse compensation."""
        self._register(hold_reserve_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.abort_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.compensated_steps(saga_id("s1")), (step_id("a"),))

    def test_abort_saga_rejects_unknown_and_terminal(self) -> None:
        """Verify aborting an unknown or terminal saga is rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.abort_saga(saga_id("missing"))
        self._start("s1")
        self.sut.run_to_completion(saga_id("s1"))
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.abort_saga(saga_id("s1"))

    def test_abort_saga_rejects_pivot_reached(self) -> None:
        """Verify aborting a saga that already completed its pivot is rejected."""
        self._register(pivot_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self.sut.step_saga(saga_id("s1"))
        with self.assertRaises(saga_coord.PivotReachedError):
            self.sut.abort_saga(saga_id("s1"))

    def test_requeue_failed_saga_validates_arguments(self) -> None:
        """Verify requeue retry and state preconditions are enforced."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self.sut.requeue_failed_saga(saga_id("s1"), 0)
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.requeue_failed_saga(saga_id("s1"), 1)
        self._start("s1")
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self.sut.requeue_failed_saga(saga_id("s1"), 1)

    def test_requeue_failed_saga_reopens_compensation(self) -> None:
        """Verify requeuing a failed pre-pivot saga reopens a fresh journal epoch."""
        self._register(hold_reserve_plan())
        payload = make_payload(quantity=5000)
        self._start("s1", payload=payload)
        self.sut.step_saga(saga_id("s1"))
        self.sut.step_saga(saga_id("s1"))
        self._fail_vault_release()
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.FAILED)
        _restore_vault_release()
        self.assertEqual(
            self.sut.requeue_failed_saga(saga_id("s1"), 1),
            saga_coord.SagaStatus.COMPENSATING,
        )
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)
        self.assertTrue(self._journal().is_terminal("s1#1"))

    def test_advance_tick_rejects_non_positive(self) -> None:
        """Verify advancing logical time by a non-positive delta is rejected."""
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.advance_tick(0)
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.advance_tick(-1)

    def test_advance_tick_expires_queued_deadline(self) -> None:
        """Verify a queued saga whose deadline elapsed is expired."""
        self._register(noop_plan())
        self.sut.configure_limits(1, 10)
        self._start("s1")
        self._start("s2", deadline_tick=5)
        self.assertEqual(self.sut.advance_tick(5), (saga_id("s2"),))
        self.assertEqual(self.sut.saga_status(saga_id("s2")), saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(self.sut.current_tick(), 5)

    def test_advance_tick_expires_uncommitted_lease(self) -> None:
        """Verify an elapsed reservation lease expires and compensates the saga."""
        self._register(reserve_chain_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.advance_tick(5), (saga_id("s1"),))
        self.assertEqual(self.sut.saga_status(saga_id("s1")), saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(self._lock().available_stock(inventory_lock.SkuId("sku-1")), 1000)

    def test_advance_tick_fails_post_pivot_deadline(self) -> None:
        """Verify a post-pivot saga whose deadline elapsed is sealed failed."""
        self._register(pivot_plan())
        self._start("s1", deadline_tick=3)
        self.sut.step_saga(saga_id("s1"))
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.advance_tick(3), (saga_id("s1"),))
        self.assertEqual(self.sut.saga_status(saga_id("s1")), saga_coord.SagaStatus.FAILED)

    def test_recover_saga_rejects_unknown(self) -> None:
        """Verify recovering an unregistered saga is rejected."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.recover_saga(saga_id("missing"))

    def test_recover_saga_drives_forward_to_completion(self) -> None:
        """Verify recovery resumes forward execution and completes the saga."""
        self._register(noop_chain_plan())
        self._start("s1")
        self.assertEqual(self.sut.recover_saga(saga_id("s1")), saga_coord.SagaStatus.COMPLETED)

    def test_recover_saga_extends_active_lease(self) -> None:
        """Verify recovery extends active leases before resuming forward execution."""
        self._register(reserve_chain_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self.assertEqual(self.sut.recover_saga(saga_id("s1")), saga_coord.SagaStatus.COMPLETED)

    def test_recover_saga_seals_unsealed_failed_step(self) -> None:
        """Verify recovery seals failed when durable history records an unsealed failure."""
        self._register(hold_reserve_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self._journal().append_event(
            "s1",
            audit_journal.EventId("manual-failure"),
            audit_journal.JournalEventKind.STEP_FAILED,
            "a",
            "history reports failure",
        )
        self.assertEqual(self.sut.recover_saga(saga_id("s1")), saga_coord.SagaStatus.FAILED)

    def test_recover_saga_handles_lease_renewal_failure(self) -> None:
        """Verify a lease renewal failure during recovery enters compensation."""
        self._register(reserve_chain_plan())
        self._start("s1")
        self.sut.step_saga(saga_id("s1"))
        self._fail_lock_extend()
        self.assertEqual(self.sut.recover_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(self.sut.step_saga(saga_id("s1")), saga_coord.SagaStatus.COMPENSATED)

    def test_submit_saga_batch_rejects_empty_and_duplicates(self) -> None:
        """Verify empty batches and duplicate identifiers are rejected."""
        self._register(noop_plan())
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(())
        duplicate_saga = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload()),
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k2"), make_payload()),
        )
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(duplicate_saga)
        duplicate_key = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload()),
            saga_coord.SagaBatchItem(saga_id("s2"), plan_id("noop"), idempotency_key("k1"), make_payload()),
        )
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(duplicate_key)

    def test_submit_saga_batch_rejects_unknown_plan(self) -> None:
        """Verify batch items referencing unregistered plans are rejected."""
        self._register(noop_plan())
        requests = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("missing"), idempotency_key("k1"), make_payload()),
        )
        with self.assertRaises(saga_coord.UnknownPlanError):
            self.sut.submit_saga_batch(requests)

    def test_submit_saga_batch_rejects_invalid_payload(self) -> None:
        """Verify batch items carrying invalid payloads are rejected."""
        self._register(noop_plan())
        requests = (
            saga_coord.SagaBatchItem(
                saga_id("s1"),
                plan_id("noop"),
                idempotency_key("k1"),
                make_payload(quantity=0),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self.sut.submit_saga_batch(requests)

    def test_submit_saga_batch_rejects_conflicts(self) -> None:
        """Verify batches conflicting with recorded sagas or idempotency keys are rejected."""
        self._register(noop_plan())
        self._start("s1", key="k1")
        conflict_key = (
            saga_coord.SagaBatchItem(saga_id("s2"), plan_id("noop"), idempotency_key("k1"), make_payload()),
        )
        with self.assertRaises(saga_coord.IdempotencyConflictError):
            self.sut.submit_saga_batch(conflict_key)
        conflict_saga = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k2"), make_payload()),
        )
        with self.assertRaises(saga_coord.DuplicateSagaError):
            self.sut.submit_saga_batch(conflict_saga)

    def test_submit_saga_batch_rejects_invalid_dependencies(self) -> None:
        """Verify unknown, self-referential, and cyclic batch dependencies are rejected."""
        self._register(noop_plan())
        unknown = (
            saga_coord.SagaBatchItem(
                saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload(),
                depends_on_sagas=(saga_id("missing"),),
            ),
        )
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self.sut.submit_saga_batch(unknown)
        self_reference = (
            saga_coord.SagaBatchItem(
                saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload(),
                depends_on_sagas=(saga_id("s1"),),
            ),
        )
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self.sut.submit_saga_batch(self_reference)
        cyclic = (
            saga_coord.SagaBatchItem(
                saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload(),
                depends_on_sagas=(saga_id("s2"),),
            ),
            saga_coord.SagaBatchItem(
                saga_id("s2"), plan_id("noop"), idempotency_key("k2"), make_payload(),
                depends_on_sagas=(saga_id("s1"),),
            ),
        )
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self.sut.submit_saga_batch(cyclic)

    def test_submit_saga_batch_rejects_invalid_deadline(self) -> None:
        """Verify batch items carrying deadlines at the current tick are rejected."""
        self._register(noop_plan())
        requests = (
            saga_coord.SagaBatchItem(
                saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload(),
                deadline_tick=0,
            ),
        )
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.submit_saga_batch(requests)

    def test_submit_saga_batch_rejects_quota_exceeded(self) -> None:
        """Verify aggregate per-account batch quotas are enforced."""
        self._register(noop_plan())
        self.sut.configure_limits(10, 1)
        requests = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload()),
            saga_coord.SagaBatchItem(saga_id("s2"), plan_id("noop"), idempotency_key("k2"), make_payload()),
        )
        with self.assertRaises(saga_coord.QuotaExceededError):
            self.sut.submit_saga_batch(requests)

    def test_submit_saga_batch_admits_in_priority_order(self) -> None:
        """Verify batch admission respects descending priority and capacity limits."""
        self._register(noop_plan())
        self.sut.configure_limits(2, 10)
        requests = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload(), priority=0),
            saga_coord.SagaBatchItem(saga_id("s2"), plan_id("noop"), idempotency_key("k2"), make_payload(), priority=5),
            saga_coord.SagaBatchItem(saga_id("s3"), plan_id("noop"), idempotency_key("k3"), make_payload(), priority=0),
        )
        statuses = self.sut.submit_saga_batch(requests)
        self.assertEqual(
            statuses,
            (
                saga_coord.SagaStatus.PENDING,
                saga_coord.SagaStatus.PENDING,
                saga_coord.SagaStatus.QUEUED,
            ),
        )
        self.assertEqual(self.sut.queued_saga_ids(), (saga_id("s3"),))

    def test_submit_saga_batch_rolls_back_on_journal_failure(self) -> None:
        """Verify persistence failure during a batch registers no partial sagas."""
        self._register(noop_plan())
        requests = (
            saga_coord.SagaBatchItem(saga_id("s1"), plan_id("noop"), idempotency_key("k1"), make_payload()),
            saga_coord.SagaBatchItem(saga_id("s2"), plan_id("noop"), idempotency_key("k2"), make_payload()),
        )
        self._fail_journal()
        with self.assertRaises(saga_coord.CoordinatorIOException):
            self.sut.submit_saga_batch(requests)
        self.assertIsNone(self.sut.saga_status(saga_id("s1")))
        self.assertIsNone(self.sut.saga_status(saga_id("s2")))

    def test_queries_report_consistent_state(self) -> None:
        """Verify observability queries report empty defaults and clock progress."""
        self.assertEqual(self.sut.current_tick(), 0)
        self.assertEqual(self.sut.active_saga_ids(), ())
        self.assertEqual(self.sut.queued_saga_ids(), ())
        self.assertEqual(self.sut.locked_resources(), ())
        self.assertIsNone(self.sut.saga_status(saga_id("missing")))
        self.assertEqual(self.sut.completed_steps(saga_id("missing")), ())
        self.assertEqual(self.sut.compensated_steps(saga_id("missing")), ())
        self.assertFalse(self.sut.plan_exists(plan_id("missing")))
        self.sut.advance_tick(2)
        self.assertEqual(self.sut.current_tick(), 2)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:37:33Z
# LAST_CHANGED: 2026-11-19T21:37:33Z
# CHANGES:
# - [2026-11-19T21:37:33Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-19T21:37:33Z
# QA_AUDIT: 2026-11-19T21:37:33Z
# TEST_REQ_AUDIT: 2026-11-19T21:37:33Z
# --- END AUTOFAB METADATA ---

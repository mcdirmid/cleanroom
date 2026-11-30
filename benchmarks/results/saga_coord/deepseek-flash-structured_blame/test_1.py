from __future__ import annotations

import unittest
from typing import Optional, Tuple

from support.lib.lifecycle import LifecycleTestCase, fake

from saga_coord_deepseek_flash_1.parts.saga_coord.lib import (
    audit_journal,
    inventory_lock,
    ledger_vault,
    saga_coord,
    saga_coord_impl,
)

_RECORDED_LEASE_IDS: list[str] = []


def _saga_id(value: str) -> saga_coord.SagaId:
    return saga_coord.SagaId(value)


def _plan_id(value: str) -> saga_coord.PlanId:
    return saga_coord.PlanId(value)


def _step_id(value: str) -> saga_coord.StepId:
    return saga_coord.StepId(value)


def _key(value: str) -> saga_coord.IdempotencyKey:
    return saga_coord.IdempotencyKey(value)


def _step(
    step: str,
    depends_on: Tuple[str, ...],
    action: saga_coord.StepKind,
    compensation: saga_coord.CompensationKind,
    target: Optional[str] = None,
    role: saga_coord.StepRole = saga_coord.StepRole.COMPENSATABLE,
) -> saga_coord.SagaStepDef:
    deps: Tuple[saga_coord.StepId, ...] = tuple(_step_id(dep) for dep in depends_on)
    target_step = _step_id(target) if target is not None else None
    return saga_coord.SagaStepDef(
        _step_id(step), deps, action, compensation, target_step, role
    )


def _override(
    step: str,
    account: str = "acct-1",
    currency: str = "USD",
    amount: int = 100,
    sku: str = "sku-1",
    quantity: int = 5,
) -> saga_coord.StepResourceOverride:
    return saga_coord.StepResourceOverride(
        _step_id(step), account, currency, amount, sku, quantity
    )


def _payload(
    account: str = "acct-1",
    currency: str = "USD",
    amount: int = 100,
    sku: str = "sku-1",
    quantity: int = 5,
    ttl_ticks: int = 5,
    overrides: Tuple[saga_coord.StepResourceOverride, ...] = (),
) -> saga_coord.SagaPayload:
    return saga_coord.SagaPayload(
        account, currency, amount, sku, quantity, ttl_ticks, overrides
    )


def _plan_noop(plan: str = "plan-noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (_step("step-a", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),),
    )


def _plan_hold(plan: str = "plan-hold") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-hold",
                (),
                saga_coord.StepKind.HOLD_FUNDS,
                saga_coord.CompensationKind.RELEASE_HOLD,
            ),
        ),
    )


def _plan_hold_capture(plan: str = "plan-hold-capture") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-hold",
                (),
                saga_coord.StepKind.HOLD_FUNDS,
                saga_coord.CompensationKind.RELEASE_HOLD,
            ),
            _step(
                "step-capture",
                ("step-hold",),
                saga_coord.StepKind.CAPTURE_FUNDS,
                saga_coord.CompensationKind.REFUND_HOLD,
                target="step-hold",
            ),
        ),
    )


def _plan_hold_then_fail(plan: str = "plan-hold-fail") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-hold",
                (),
                saga_coord.StepKind.HOLD_FUNDS,
                saga_coord.CompensationKind.RELEASE_HOLD,
            ),
            _step(
                "step-reserve",
                ("step-hold",),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
        ),
    )


def _plan_hold_capture_then_fail(
    plan: str = "plan-hold-capture-fail",
) -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-hold",
                (),
                saga_coord.StepKind.HOLD_FUNDS,
                saga_coord.CompensationKind.RELEASE_HOLD,
            ),
            _step(
                "step-capture",
                ("step-hold",),
                saga_coord.StepKind.CAPTURE_FUNDS,
                saga_coord.CompensationKind.REFUND_HOLD,
                target="step-hold",
            ),
            _step(
                "step-reserve",
                ("step-capture",),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
        ),
    )


def _plan_pivot(plan: str = "plan-pivot") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
            _step(
                "step-pivot",
                ("step-reserve",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.PIVOT,
            ),
            _step(
                "step-tail",
                ("step-pivot",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.RETRIABLE,
            ),
        ),
    )


def _plan_post_pivot_commit(plan: str = "plan-post-pivot") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
            _step(
                "step-pivot",
                ("step-reserve",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.PIVOT,
            ),
            _step(
                "step-commit",
                ("step-pivot",),
                saga_coord.StepKind.COMMIT_STOCK,
                saga_coord.CompensationKind.NONE,
                target="step-reserve",
                role=saga_coord.StepRole.RETRIABLE,
            ),
        ),
    )


def _plan_hold_reserve(plan: str = "plan-hold-reserve") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-hold",
                (),
                saga_coord.StepKind.HOLD_FUNDS,
                saga_coord.CompensationKind.RELEASE_HOLD,
            ),
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
        ),
    )


def _plan_multi_noop(plan: str = "plan-multi-noop") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step("step-c", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),
            _step("step-a", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),
            _step("step-b", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),
        ),
    )


def _plan_reserve_tail(plan: str = "plan-reserve-tail") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
            _step(
                "step-tail",
                ("step-reserve",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
            ),
        ),
    )


def _plan_pivot_tail(plan: str = "plan-pivot-tail") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
            _step(
                "step-pivot",
                ("step-reserve",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.PIVOT,
            ),
            _step(
                "step-tail",
                ("step-pivot",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.RETRIABLE,
            ),
        ),
    )


def _plan_renew(plan: str = "plan-renew") -> saga_coord.SagaPlan:
    return saga_coord.SagaPlan(
        _plan_id(plan),
        (
            _step(
                "step-reserve",
                (),
                saga_coord.StepKind.RESERVE_STOCK,
                saga_coord.CompensationKind.RELEASE_STOCK,
            ),
            _step(
                "step-pivot",
                ("step-reserve",),
                saga_coord.StepKind.NOOP,
                saga_coord.CompensationKind.NONE,
                role=saga_coord.StepRole.PIVOT,
            ),
            _step(
                "step-renew",
                ("step-pivot",),
                saga_coord.StepKind.RENEW_LEASE,
                saga_coord.CompensationKind.NONE,
                target="step-reserve",
                role=saga_coord.StepRole.RETRIABLE,
            ),
        ),
    )


def _batch_item(
    saga: str,
    plan: str,
    key: str,
    payload: saga_coord.SagaPayload,
    priority: int = 0,
    depends_on: Tuple[str, ...] = (),
    isolation: saga_coord.IsolationLevel = saga_coord.IsolationLevel.READ_COMMITTED,
    deadline_tick: Optional[int] = None,
) -> saga_coord.SagaBatchItem:
    return saga_coord.SagaBatchItem(
        _saga_id(saga),
        _plan_id(plan),
        _key(key),
        payload,
        priority,
        tuple(_saga_id(dep) for dep in depends_on),
        isolation,
        deadline_tick,
    )


class SagaCoordinatorImplTest(LifecycleTestCase):
    """Unit tests for the distributed saga coordinator implementation."""

    target = saga_coord_impl.SagaCoordinatorImpl

    @fake(audit_journal.AuditJournal)
    class FakeAuditJournal:
        tier = "system"

        def __init__(self) -> None:
            self._events: dict[str, list[audit_journal.JournalEvent]] = {}
            self._event_ids: dict[str, set[audit_journal.EventId]] = {}
            self._terminal: set[str] = set()

        def _find(
            self, saga_id: str, event_id: audit_journal.EventId
        ) -> Optional[audit_journal.JournalEvent]:
            for event in self._events.get(saga_id, []):
                if event.event_id == event_id:
                    return event
            return None

        def append_event(
            self,
            saga_id: str,
            event_id: audit_journal.EventId,
            kind: audit_journal.JournalEventKind,
            step_id: str,
            detail: str,
        ) -> audit_journal.JournalEvent:
            if saga_id == "saga-journal-io":
                raise audit_journal.JournalIOException("journal unavailable")
            existing = self._find(saga_id, event_id)
            if existing is not None:
                return existing
            if self.is_terminal(saga_id):
                raise audit_journal.TerminalSagaError("saga is terminal")
            events = self._events.setdefault(saga_id, [])
            event = audit_journal.JournalEvent(
                event_id, saga_id, len(events) + 1, kind, step_id, detail
            )
            events.append(event)
            self._event_ids.setdefault(saga_id, set()).add(event_id)
            return event

        def read_saga_events(
            self, saga_id: str
        ) -> Tuple[audit_journal.JournalEvent, ...]:
            if saga_id == "saga-read-io":
                raise audit_journal.JournalIOException("journal unreadable")
            return tuple(self._events.get(saga_id, ()))

        def mark_terminal(
            self,
            saga_id: str,
            event_id: audit_journal.EventId,
            detail: str,
        ) -> audit_journal.JournalEvent:
            existing = self._find(saga_id, event_id)
            if existing is not None:
                self._terminal.add(saga_id)
                return existing
            if self.is_terminal(saga_id):
                raise audit_journal.TerminalSagaError("saga is terminal")
            event = self.append_event(
                saga_id,
                event_id,
                audit_journal.JournalEventKind.SAGA_TERMINATED,
                "",
                detail,
            )
            self._terminal.add(saga_id)
            return event

        def event_count(self, saga_id: str) -> int:
            return len(self._events.get(saga_id, []))

        def is_terminal(self, saga_id: str) -> bool:
            return saga_id in self._terminal

        def event_exists(
            self, saga_id: str, event_id: audit_journal.EventId
        ) -> bool:
            return event_id in self._event_ids.get(saga_id, set())

        def is_writable(self) -> bool:
            return True

    @fake(ledger_vault.LedgerVault)
    class FakeLedgerVault:
        tier = "system"

        def __init__(self) -> None:
            self._holds: dict[str, ledger_vault.HoldRecord] = {}
            self._balances: dict[tuple[str, str], int] = {}

        def _balance_key(
            self,
            account_id: ledger_vault.AccountId,
            currency: ledger_vault.CurrencyCode,
        ) -> tuple[str, str]:
            return (str(account_id), str(currency))

        def hold(
            self,
            hold_id: ledger_vault.HoldId,
            account_id: ledger_vault.AccountId,
            currency: ledger_vault.CurrencyCode,
            amount: int,
        ) -> ledger_vault.HoldRecord:
            if amount <= 0:
                raise ledger_vault.InvalidAmountError("amount must be positive")
            if self.hold_exists(hold_id):
                raise ledger_vault.DuplicateHoldError("hold already registered")
            if str(account_id) == "unavailable":
                raise ledger_vault.VaultUnavailableException("vault unavailable")
            if self.available_balance(account_id, currency) < amount:
                raise ledger_vault.InsufficientFundsError("insufficient funds")
            record = ledger_vault.HoldRecord(
                hold_id, account_id, currency, amount, ledger_vault.HoldStatus.HELD
            )
            self._holds[str(hold_id)] = record
            balance_key = self._balance_key(account_id, currency)
            self._balances[balance_key] = self.available_balance(account_id, currency) - amount
            return record

        def capture(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            record = self._holds.get(str(hold_id))
            if record is None:
                raise ledger_vault.UnknownHoldError("unknown hold")
            if record.status == ledger_vault.HoldStatus.EXPIRED:
                raise ledger_vault.HoldExpiredError("hold expired")
            if record.status != ledger_vault.HoldStatus.HELD:
                raise ledger_vault.InvalidHoldStateError("hold is not held")
            captured = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.CAPTURED,
            )
            self._holds[str(hold_id)] = captured
            return captured

        def release(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            record = self._holds.get(str(hold_id))
            if record is None:
                raise ledger_vault.UnknownHoldError("unknown hold")
            if str(record.account_id) == "release-fail":
                raise ledger_vault.VaultUnavailableException("vault unavailable")
            if record.status == ledger_vault.HoldStatus.EXPIRED:
                raise ledger_vault.HoldExpiredError("hold expired")
            if record.status != ledger_vault.HoldStatus.HELD:
                raise ledger_vault.InvalidHoldStateError("hold is not held")
            released = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.RELEASED,
            )
            self._holds[str(hold_id)] = released
            balance_key = self._balance_key(record.account_id, record.currency)
            self._balances[balance_key] = (
                self.available_balance(record.account_id, record.currency) + record.amount
            )
            return released

        def refund(self, hold_id: ledger_vault.HoldId) -> ledger_vault.HoldRecord:
            record = self._holds.get(str(hold_id))
            if record is None:
                raise ledger_vault.UnknownHoldError("unknown hold")
            if record.status != ledger_vault.HoldStatus.CAPTURED:
                raise ledger_vault.InvalidHoldStateError("hold is not captured")
            refunded = ledger_vault.HoldRecord(
                record.hold_id,
                record.account_id,
                record.currency,
                record.amount,
                ledger_vault.HoldStatus.REFUNDED,
            )
            self._holds[str(hold_id)] = refunded
            balance_key = self._balance_key(record.account_id, record.currency)
            self._balances[balance_key] = (
                self.available_balance(record.account_id, record.currency) + record.amount
            )
            return refunded

        def available_balance(
            self,
            account_id: ledger_vault.AccountId,
            currency: ledger_vault.CurrencyCode,
        ) -> int:
            return self._balances.get(self._balance_key(account_id, currency), 1000)

        def hold_exists(self, hold_id: ledger_vault.HoldId) -> bool:
            return str(hold_id) in self._holds

        def hold_status(
            self, hold_id: ledger_vault.HoldId
        ) -> Optional[ledger_vault.HoldStatus]:
            record = self._holds.get(str(hold_id))
            return record.status if record is not None else None

        def held_amount(self, hold_id: ledger_vault.HoldId) -> int:
            record = self._holds.get(str(hold_id))
            return record.amount if record is not None else 0

        def is_available(self) -> bool:
            return True

        def total_holds(self) -> int:
            return len(self._holds)

    @fake(inventory_lock.InventoryLock)
    class FakeInventoryLock:
        tier = "system"

        def __init__(self) -> None:
            self._stock: dict[str, int] = {}
            self._leases: dict[str, inventory_lock.LeaseRecord] = {}

        def reserve(
            self,
            lease_id: inventory_lock.LeaseId,
            sku: inventory_lock.SkuId,
            quantity: int,
            ttl_ticks: int,
        ) -> inventory_lock.LeaseRecord:
            if quantity <= 0 or ttl_ticks <= 0:
                raise inventory_lock.InvalidQuantityError("quantity must be positive")
            if self.lease_exists(lease_id):
                raise inventory_lock.DuplicateLeaseError("lease already registered")
            if str(sku) == "sku-out-of-stock":
                raise inventory_lock.OutOfStockError("out of stock")
            if str(sku) == "sku-lock-timeout":
                raise inventory_lock.LockTimeoutException("lock timeout")
            if self.available_stock(sku) < quantity:
                raise inventory_lock.OutOfStockError("out of stock")
            record = inventory_lock.LeaseRecord(
                lease_id,
                sku,
                quantity,
                ttl_ticks,
                inventory_lock.LeaseStatus.RESERVED,
            )
            self._leases[str(lease_id)] = record
            _RECORDED_LEASE_IDS.append(str(lease_id))
            self._stock[str(sku)] = self.available_stock(sku) - quantity
            return record

        def commit(
            self, lease_id: inventory_lock.LeaseId
        ) -> inventory_lock.LeaseRecord:
            record = self._leases.get(str(lease_id))
            if record is None:
                raise inventory_lock.UnknownLeaseError("unknown lease")
            if record.status == inventory_lock.LeaseStatus.EXPIRED:
                raise inventory_lock.LeaseExpiredError("lease expired")
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError("lease is not reserved")
            if str(record.sku).endswith("-timeout"):
                raise inventory_lock.LockTimeoutException("lock timeout")
            committed = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks,
                inventory_lock.LeaseStatus.COMMITTED,
            )
            self._leases[str(lease_id)] = committed
            return committed

        def release(
            self, lease_id: inventory_lock.LeaseId
        ) -> inventory_lock.LeaseRecord:
            record = self._leases.get(str(lease_id))
            if record is None:
                raise inventory_lock.UnknownLeaseError("unknown lease")
            if record.status == inventory_lock.LeaseStatus.EXPIRED:
                raise inventory_lock.LeaseExpiredError("lease expired")
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError("lease is not reserved")
            released = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks,
                inventory_lock.LeaseStatus.RELEASED,
            )
            self._leases[str(lease_id)] = released
            self._stock[str(record.sku)] = (
                self.available_stock(record.sku) + record.quantity
            )
            return released

        def extend_lease(
            self, lease_id: inventory_lock.LeaseId, extra_ticks: int
        ) -> inventory_lock.LeaseRecord:
            record = self._leases.get(str(lease_id))
            if extra_ticks <= 0:
                raise inventory_lock.InvalidQuantityError("extra ticks must be positive")
            if record is None:
                raise inventory_lock.UnknownLeaseError("unknown lease")
            if record.status == inventory_lock.LeaseStatus.EXPIRED:
                raise inventory_lock.LeaseExpiredError("lease expired")
            if record.status != inventory_lock.LeaseStatus.RESERVED:
                raise inventory_lock.InvalidLeaseStateError("lease is not reserved")
            if str(record.sku).endswith("-timeout"):
                raise inventory_lock.LockTimeoutException("lock timeout")
            extended = inventory_lock.LeaseRecord(
                record.lease_id,
                record.sku,
                record.quantity,
                record.ttl_ticks + extra_ticks,
                record.status,
            )
            self._leases[str(lease_id)] = extended
            return extended

        def available_stock(self, sku: inventory_lock.SkuId) -> int:
            return self._stock.get(str(sku), 1000)

        def lease_exists(self, lease_id: inventory_lock.LeaseId) -> bool:
            return str(lease_id) in self._leases

        def lease_status(
            self, lease_id: inventory_lock.LeaseId
        ) -> Optional[inventory_lock.LeaseStatus]:
            record = self._leases.get(str(lease_id))
            return record.status if record is not None else None

        def lease_quantity(self, lease_id: inventory_lock.LeaseId) -> int:
            record = self._leases.get(str(lease_id))
            return record.quantity if record is not None else 0

        def lease_ttl(self, lease_id: inventory_lock.LeaseId) -> int:
            record = self._leases.get(str(lease_id))
            return record.ttl_ticks if record is not None else 0

        def is_healthy(self) -> bool:
            return True

    def _ledger(self) -> ledger_vault.LedgerVault:
        return self.get_fake(ledger_vault.LedgerVault)

    def _inventory(self) -> inventory_lock.InventoryLock:
        return self.get_fake(inventory_lock.InventoryLock)

    def _journal(self) -> audit_journal.AuditJournal:
        return self.get_fake(audit_journal.AuditJournal)

    def _kinds(self, saga: str) -> set[audit_journal.JournalEventKind]:
        return {event.kind for event in self._journal().read_saga_events(saga)}

    def _last_lease_id(self) -> inventory_lock.LeaseId:
        return inventory_lock.LeaseId(_RECORDED_LEASE_IDS[-1])

    def _drive_to_terminal(self, saga: str) -> saga_coord.SagaStatus:
        status = self.sut.saga_status(_saga_id(saga))
        if status in (
            saga_coord.SagaStatus.COMPLETED,
            saga_coord.SagaStatus.COMPENSATED,
            saga_coord.SagaStatus.FAILED,
        ):
            return status
        return self.sut.run_to_completion(_saga_id(saga))

    def _set_limits(self, max_active: int, max_per_account: int) -> None:
        self.sut.configure_limits(max_active, max_per_account)

    def _register(self, plan: saga_coord.SagaPlan) -> None:
        self.sut.register_saga_plan(plan)

    def _start(
        self,
        saga: str,
        plan: str,
        key: str,
        payload: saga_coord.SagaPayload,
        priority: int = 0,
        depends_on: Tuple[str, ...] = (),
        isolation: saga_coord.IsolationLevel = saga_coord.IsolationLevel.READ_COMMITTED,
        deadline_tick: Optional[int] = None,
    ) -> saga_coord.SagaStatus:
        return self.sut.start_saga(
            _saga_id(saga),
            _plan_id(plan),
            _key(key),
            payload,
            priority,
            tuple(_saga_id(dep) for dep in depends_on),
            isolation,
            deadline_tick,
        )

    def test_register_plan_makes_plan_visible(self) -> None:
        """Verify a valid plan can be registered and queried."""
        plan = _plan_noop()
        self._register(plan)
        self.assertTrue(self.sut.plan_exists(_plan_id("plan-noop")))

    def test_register_duplicate_plan_raises(self) -> None:
        """Verify registering the same plan identifier twice raises DuplicatePlanError."""
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.DuplicatePlanError):
            self._register(_plan_noop())

    def test_register_empty_plan_raises(self) -> None:
        """Verify a plan without steps raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(_plan_id("plan-empty"), ())
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_negative_retry_budget_raises(self) -> None:
        """Verify a negative compensation retry budget raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-negative-retries"),
            (_step("step-a", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),),
            -1,
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_duplicate_step_ids_raises(self) -> None:
        """Verify duplicate step identifiers raise InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-duplicate-steps"),
            (
                _step("step-a", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),
                _step("step-a", (), saga_coord.StepKind.NOOP, saga_coord.CompensationKind.NONE),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_unknown_dependency_raises(self) -> None:
        """Verify a dependency on an unknown step raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-unknown-dependency"),
            (
                _step(
                    "step-a",
                    ("step-missing",),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_cyclic_dependency_raises(self) -> None:
        """Verify a cyclic step dependency raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-cycle"),
            (
                _step(
                    "step-a",
                    ("step-b",),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                ),
                _step(
                    "step-b",
                    ("step-a",),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_capture_without_target_raises(self) -> None:
        """Verify capturing funds without a target step raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-capture-no-target"),
            (
                _step(
                    "step-capture",
                    (),
                    saga_coord.StepKind.CAPTURE_FUNDS,
                    saga_coord.CompensationKind.REFUND_HOLD,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_multiple_pivots_on_path_raises(self) -> None:
        """Verify two pivot steps on one dependency path raise InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-two-pivots"),
            (
                _step(
                    "step-first-pivot",
                    (),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                    role=saga_coord.StepRole.PIVOT,
                ),
                _step(
                    "step-second-pivot",
                    ("step-first-pivot",),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                    role=saga_coord.StepRole.PIVOT,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_compensatable_step_after_pivot_raises(self) -> None:
        """Verify a compensatable step after the pivot raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-compensatable-after-pivot"),
            (
                _step(
                    "step-pivot",
                    (),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                    role=saga_coord.StepRole.PIVOT,
                ),
                _step(
                    "step-late",
                    ("step-pivot",),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.NONE,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_register_pivot_with_compensation_raises(self) -> None:
        """Verify a pivot step declaring a compensation raises InvalidPlanError."""
        plan = saga_coord.SagaPlan(
            _plan_id("plan-pivot-compensation"),
            (
                _step(
                    "step-pivot",
                    (),
                    saga_coord.StepKind.NOOP,
                    saga_coord.CompensationKind.RELEASE_HOLD,
                    role=saga_coord.StepRole.PIVOT,
                ),
            ),
        )
        with self.assertRaises(saga_coord.InvalidPlanError):
            self._register(plan)

    def test_configure_limits_rejects_non_positive_active(self) -> None:
        """Verify a non-positive active saga limit raises InvalidSagaStateError."""
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self._set_limits(0, 10)

    def test_configure_limits_rejects_non_positive_per_account(self) -> None:
        """Verify a non-positive per-account limit raises InvalidSagaStateError."""
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self._set_limits(10, 0)

    def test_configure_limits_admits_queued_saga(self) -> None:
        """Verify raising the active limit admits previously queued sagas."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self.assertEqual(
            self._start("saga-a", "plan-noop", "key-a", _payload(account="acct-a")),
            saga_coord.SagaStatus.PENDING,
        )
        self.assertEqual(
            self._start("saga-b", "plan-noop", "key-b", _payload(account="acct-b")),
            saga_coord.SagaStatus.QUEUED,
        )
        self.assertEqual(self.sut.queued_saga_ids(), (_saga_id("saga-b"),))
        self._set_limits(2, 10)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-b")), saga_coord.SagaStatus.PENDING
        )
        self.assertEqual(
            self.sut.active_saga_ids(), (_saga_id("saga-a"), _saga_id("saga-b"))
        )

    def test_configure_limits_admits_by_descending_priority(self) -> None:
        """Verify queued sagas are admitted in descending priority order."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self._start("saga-base", "plan-noop", "key-base", _payload(account="acct-base"))
        self._start(
            "saga-low", "plan-noop", "key-low", _payload(account="acct-low"), priority=1
        )
        self._start(
            "saga-high",
            "plan-noop",
            "key-high",
            _payload(account="acct-high"),
            priority=10,
        )
        self.assertEqual(
            self.sut.queued_saga_ids(), (_saga_id("saga-high"), _saga_id("saga-low"))
        )
        self._set_limits(2, 10)
        self.assertEqual(self.sut.queued_saga_ids(), (_saga_id("saga-low"),))
        self.assertIn(_saga_id("saga-high"), self.sut.active_saga_ids())

    def test_start_saga_admits_pending(self) -> None:
        """Verify a valid saga start is admitted in pending state."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        status = self._start("saga-1", "plan-noop", "key-1", _payload())
        self.assertEqual(status, saga_coord.SagaStatus.PENDING)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-1")), saga_coord.SagaStatus.PENDING
        )
        self.assertEqual(self.sut.active_saga_ids(), (_saga_id("saga-1"),))
        self.assertIn(
            audit_journal.JournalEventKind.SAGA_STARTED, self._kinds("saga-1")
        )

    def test_start_saga_queues_when_capacity_full(self) -> None:
        """Verify a saga is queued when active capacity is exhausted."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(account="acct-a"))
        status = self._start("saga-2", "plan-noop", "key-2", _payload(account="acct-b"))
        self.assertEqual(status, saga_coord.SagaStatus.QUEUED)
        self.assertEqual(self.sut.queued_saga_ids(), (_saga_id("saga-2"),))

    def test_start_saga_unknown_plan_raises(self) -> None:
        """Verify starting against an unregistered plan raises UnknownPlanError."""
        with self.assertRaises(saga_coord.UnknownPlanError):
            self._start("saga-1", "plan-missing", "key-1", _payload())

    def test_start_saga_empty_account_raises(self) -> None:
        """Verify an empty account identifier raises InvalidPayloadError."""
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("saga-1", "plan-noop", "key-1", _payload(account=""))

    def test_start_saga_duplicate_step_override_raises(self) -> None:
        """Verify duplicate step override identifiers raise InvalidPayloadError."""
        self._register(_plan_noop())
        payload = _payload(overrides=(_override("step-a"), _override("step-a")))
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("saga-1", "plan-noop", "key-1", payload)

    def test_start_saga_non_positive_ttl_raises(self) -> None:
        """Verify a non-positive reservation lease duration raises InvalidPayloadError."""
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self._start("saga-1", "plan-noop", "key-1", _payload(ttl_ticks=0))

    def test_start_saga_idempotent_replay_returns_status(self) -> None:
        """Verify replaying the same idempotency key returns the existing status."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        payload = _payload()
        first = self._start("saga-1", "plan-noop", "key-1", payload)
        second = self._start("saga-1", "plan-noop", "key-1", payload)
        self.assertEqual(first, saga_coord.SagaStatus.PENDING)
        self.assertEqual(second, saga_coord.SagaStatus.PENDING)
        self.assertEqual(self.sut.active_saga_ids(), (_saga_id("saga-1"),))

    def test_start_saga_duplicate_id_different_key_raises(self) -> None:
        """Verify reusing a saga identifier with a new key raises DuplicateSagaError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        with self.assertRaises(saga_coord.DuplicateSagaError):
            self._start("saga-1", "plan-noop", "key-2", _payload())

    def test_start_saga_idempotency_conflict_raises(self) -> None:
        """Verify reusing an idempotency key for another saga raises a conflict error."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        with self.assertRaises(saga_coord.IdempotencyConflictError):
            self._start("saga-2", "plan-noop", "key-1", _payload())

    def test_start_saga_self_dependency_raises(self) -> None:
        """Verify a saga depending on itself raises InvalidSagaDependencyError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self._start(
                "saga-1",
                "plan-noop",
                "key-1",
                _payload(),
                depends_on=("saga-1",),
            )

    def test_start_saga_unknown_dependency_raises(self) -> None:
        """Verify a dependency on an unknown saga raises InvalidSagaDependencyError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self._start(
                "saga-1",
                "plan-noop",
                "key-1",
                _payload(),
                depends_on=("saga-missing",),
            )

    def test_start_saga_past_deadline_raises(self) -> None:
        """Verify a deadline at or before the current tick raises InvalidTickError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.InvalidTickError):
            self._start("saga-1", "plan-noop", "key-1", _payload(), deadline_tick=0)

    def test_start_saga_quota_exceeded_raises(self) -> None:
        """Verify starting beyond the per-account limit raises QuotaExceededError."""
        self._set_limits(10, 1)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(account="acct-a"))
        with self.assertRaises(saga_coord.QuotaExceededError):
            self._start("saga-2", "plan-noop", "key-2", _payload(account="acct-a"))

    def test_start_saga_journal_failure_leaves_no_state(self) -> None:
        """Verify a journal persistence failure raises CoordinatorIOException without state."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        with self.assertRaises(saga_coord.CoordinatorIOException):
            self._start("saga-journal-io", "plan-noop", "key-io", _payload())
        self.assertIsNone(self.sut.saga_status(_saga_id("saga-journal-io")))
        self.assertEqual(self.sut.active_saga_ids(), ())

    def test_start_saga_serializable_locks_resources(self) -> None:
        """Verify serializable sagas lock resources exclusively at admission."""
        self._set_limits(10, 10)
        self._register(_plan_hold())
        status = self._start(
            "saga-lock",
            "plan-hold",
            "key-lock",
            _payload(),
            isolation=saga_coord.IsolationLevel.SERIALIZABLE,
        )
        self.assertEqual(status, saga_coord.SagaStatus.PENDING)
        locked = self.sut.locked_resources()
        self.assertTrue(len(locked) > 0)
        self.assertEqual(locked, tuple(sorted(locked)))
        conflict = self._start(
            "saga-lock-2",
            "plan-hold",
            "key-lock-2",
            _payload(),
            isolation=saga_coord.IsolationLevel.SERIALIZABLE,
        )
        self.assertEqual(conflict, saga_coord.SagaStatus.QUEUED)
        self.assertIn(_saga_id("saga-lock-2"), self.sut.queued_saga_ids())

    def test_step_saga_advances_one_forward_wave(self) -> None:
        """Verify one step call completes only the currently ready wave."""
        self._set_limits(10, 10)
        self._register(_plan_hold_capture())
        self._start("saga-1", "plan-hold-capture", "key-1", _payload())
        status = self.sut.step_saga(_saga_id("saga-1"))
        self.assertNotIn(
            status,
            (
                saga_coord.SagaStatus.COMPLETED,
                saga_coord.SagaStatus.COMPENSATED,
                saga_coord.SagaStatus.FAILED,
            ),
        )
        self.assertEqual(
            set(self.sut.completed_steps(_saga_id("saga-1"))),
            {_step_id("step-hold")},
        )
        self.assertEqual(set(self.sut.compensated_steps(_saga_id("saga-1"))), set())

    def test_step_saga_unknown_raises(self) -> None:
        """Verify stepping an unknown saga raises UnknownSagaError."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.step_saga(_saga_id("saga-missing"))

    def test_step_saga_queued_raises(self) -> None:
        """Verify stepping a queued saga raises SagaQueuedError."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(account="acct-a"))
        self._start("saga-2", "plan-noop", "key-2", _payload(account="acct-b"))
        with self.assertRaises(saga_coord.SagaQueuedError):
            self.sut.step_saga(_saga_id("saga-2"))

    def test_step_saga_terminal_raises(self) -> None:
        """Verify stepping a terminal saga raises SagaTerminalError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.step_saga(_saga_id("saga-1"))

    def test_run_to_completion_unknown_raises(self) -> None:
        """Verify running an unknown saga raises UnknownSagaError."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.run_to_completion(_saga_id("saga-missing"))

    def test_run_to_completion_queued_raises(self) -> None:
        """Verify running a queued saga raises SagaQueuedError."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(account="acct-a"))
        self._start("saga-2", "plan-noop", "key-2", _payload(account="acct-b"))
        with self.assertRaises(saga_coord.SagaQueuedError):
            self.sut.run_to_completion(_saga_id("saga-2"))

    def test_run_to_completion_terminal_raises(self) -> None:
        """Verify running a terminal saga raises SagaTerminalError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        self.sut.run_to_completion(_saga_id("saga-1"))
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.run_to_completion(_saga_id("saga-1"))

    def test_run_to_completion_completes_hold_and_capture(self) -> None:
        """Verify forward execution drives a saga to completion and dispatches collaborators."""
        self._set_limits(10, 10)
        self._register(_plan_hold_capture())
        self._start("saga-1", "plan-hold-capture", "key-1", _payload())
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(
            set(self.sut.completed_steps(_saga_id("saga-1"))),
            {_step_id("step-hold"), _step_id("step-capture")},
        )
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-1"), ledger_vault.CurrencyCode("USD")
            ),
            900,
        )
        self.assertEqual(self._ledger().total_holds(), 1)
        kinds = self._kinds("saga-1")
        self.assertIn(audit_journal.JournalEventKind.SAGA_STARTED, kinds)
        self.assertIn(audit_journal.JournalEventKind.STEP_COMPLETED, kinds)
        self.assertIn(audit_journal.JournalEventKind.SAGA_TERMINATED, kinds)
        self.assertTrue(self._journal().is_terminal("saga-1"))
        self.assertEqual(self.sut.locked_resources(), ())

    def test_run_to_completion_pre_pivot_failure_compensates(self) -> None:
        """Verify a pre-pivot step failure rolls back completed work and terminates compensated."""
        self._set_limits(10, 10)
        self._register(_plan_hold_then_fail())
        self._start("saga-1", "plan-hold-fail", "key-1", _payload(sku="sku-out-of-stock"))
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(
            set(self.sut.compensated_steps(_saga_id("saga-1"))),
            {_step_id("step-hold")},
        )
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-1"), ledger_vault.CurrencyCode("USD")
            ),
            1000,
        )
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-out-of-stock")),
            1000,
        )
        kinds = self._kinds("saga-1")
        self.assertIn(audit_journal.JournalEventKind.STEP_FAILED, kinds)
        self.assertIn(audit_journal.JournalEventKind.STEP_COMPENSATED, kinds)
        self.assertIn(audit_journal.JournalEventKind.SAGA_TERMINATED, kinds)
        self.assertTrue(self._journal().is_terminal("saga-1"))

    def test_run_to_completion_post_pivot_retry_exhaustion_seals_failed(self) -> None:
        """Verify a post-pivot retriable failure seals failed without compensation."""
        self._set_limits(10, 10)
        self._register(_plan_post_pivot_commit())
        self._start("saga-1", "plan-post-pivot", "key-1", _payload(sku="sku-timeout"))
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.FAILED)
        self.assertEqual(set(self.sut.compensated_steps(_saga_id("saga-1"))), set())
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-timeout")), 995
        )
        kinds = self._kinds("saga-1")
        self.assertIn(audit_journal.JournalEventKind.STEP_FAILED, kinds)
        self.assertIn(audit_journal.JournalEventKind.SAGA_TERMINATED, kinds)
        self.assertNotIn(audit_journal.JournalEventKind.STEP_COMPENSATED, kinds)
        self.assertTrue(self._journal().is_terminal("saga-1"))

    def test_run_to_completion_refunds_captured_hold(self) -> None:
        """Verify compensation refunds a captured hold instead of releasing it."""
        self._set_limits(10, 10)
        self._register(_plan_hold_capture_then_fail())
        self._start(
            "saga-1", "plan-hold-capture-fail", "key-1", _payload(sku="sku-out-of-stock")
        )
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-1"), ledger_vault.CurrencyCode("USD")
            ),
            1000,
        )
        self.assertEqual(self._ledger().total_holds(), 1)
        self.assertIn(
            audit_journal.JournalEventKind.STEP_COMPENSATED, self._kinds("saga-1")
        )

    def test_abort_saga_compensates_completed_steps(self) -> None:
        """Verify aborting a pre-pivot saga transitions to compensating and rolls back."""
        self._set_limits(10, 10)
        self._register(_plan_hold_capture())
        self._start("saga-1", "plan-hold-capture", "key-1", _payload())
        self.sut.step_saga(_saga_id("saga-1"))
        aborted = self.sut.abort_saga(_saga_id("saga-1"))
        self.assertEqual(aborted, saga_coord.SagaStatus.COMPENSATING)
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-1"), ledger_vault.CurrencyCode("USD")
            ),
            1000,
        )
        kinds = self._kinds("saga-1")
        self.assertIn(audit_journal.JournalEventKind.STEP_FAILED, kinds)
        self.assertIn(audit_journal.JournalEventKind.STEP_COMPENSATED, kinds)

    def test_abort_saga_without_completed_steps_seals_compensated(self) -> None:
        """Verify aborting a saga with no completed steps seals compensated immediately."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        status = self.sut.abort_saga(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertTrue(self._journal().is_terminal("saga-1"))
        self.assertEqual(set(self.sut.compensated_steps(_saga_id("saga-1"))), set())

    def test_abort_saga_unknown_raises(self) -> None:
        """Verify aborting an unknown saga raises UnknownSagaError."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.abort_saga(_saga_id("saga-missing"))

    def test_abort_saga_terminal_raises(self) -> None:
        """Verify aborting a terminal saga raises SagaTerminalError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        self.sut.run_to_completion(_saga_id("saga-1"))
        with self.assertRaises(saga_coord.SagaTerminalError):
            self.sut.abort_saga(_saga_id("saga-1"))

    def test_abort_saga_after_pivot_raises(self) -> None:
        """Verify aborting after pivot completion raises PivotReachedError."""
        self._set_limits(10, 10)
        self._register(_plan_pivot())
        self._start("saga-1", "plan-pivot", "key-1", _payload())
        self.sut.step_saga(_saga_id("saga-1"))
        status = self.sut.step_saga(_saga_id("saga-1"))
        self.assertNotIn(
            status,
            (
                saga_coord.SagaStatus.COMPLETED,
                saga_coord.SagaStatus.COMPENSATED,
                saga_coord.SagaStatus.FAILED,
            ),
        )
        with self.assertRaises(saga_coord.PivotReachedError):
            self.sut.abort_saga(_saga_id("saga-1"))

    def test_requeue_failed_saga_rejects_non_positive_retries(self) -> None:
        """Verify requeuing a failed saga with non-positive retries raises InvalidPayloadError."""
        self._set_limits(10, 10)
        self._register(_plan_hold_then_fail())
        self._start(
            "saga-1",
            "plan-hold-fail",
            "key-1",
            _payload(account="release-fail", sku="sku-out-of-stock"),
        )
        failed = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(failed, saga_coord.SagaStatus.FAILED)
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self.sut.requeue_failed_saga(_saga_id("saga-1"), 0)

    def test_requeue_failed_saga_unknown_raises(self) -> None:
        """Verify requeuing an unknown saga raises UnknownSagaError."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.requeue_failed_saga(_saga_id("saga-missing"), 1)

    def test_requeue_failed_saga_requires_failed_state(self) -> None:
        """Verify requeuing a non-failed saga raises InvalidSagaStateError."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        with self.assertRaises(saga_coord.InvalidSagaStateError):
            self.sut.requeue_failed_saga(_saga_id("saga-1"), 1)

    def test_requeue_failed_saga_reopens_compensation(self) -> None:
        """Verify requeuing a failed pre-pivot saga reopens compensation with fresh budget."""
        self._set_limits(10, 10)
        self._register(_plan_hold_then_fail())
        self._start(
            "saga-1",
            "plan-hold-fail",
            "key-1",
            _payload(account="release-fail", sku="sku-out-of-stock"),
        )
        failed = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(failed, saga_coord.SagaStatus.FAILED)
        reopened = self.sut.requeue_failed_saga(_saga_id("saga-1"), 2)
        self.assertEqual(reopened, saga_coord.SagaStatus.COMPENSATING)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-1")),
            saga_coord.SagaStatus.COMPENSATING,
        )

    def test_requeue_failed_saga_after_pivot_raises(self) -> None:
        """Verify requeuing a failed post-pivot saga raises PivotReachedError."""
        self._set_limits(10, 10)
        self._register(_plan_post_pivot_commit())
        self._start("saga-1", "plan-post-pivot", "key-1", _payload(sku="sku-timeout"))
        failed = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(failed, saga_coord.SagaStatus.FAILED)
        with self.assertRaises(saga_coord.PivotReachedError):
            self.sut.requeue_failed_saga(_saga_id("saga-1"), 1)

    def test_advance_tick_rejects_zero(self) -> None:
        """Verify advancing the logical clock by zero raises InvalidTickError."""
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.advance_tick(0)

    def test_advance_tick_rejects_negative(self) -> None:
        """Verify advancing the logical clock by a negative delta raises InvalidTickError."""
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.advance_tick(-1)

    def test_advance_tick_expires_past_deadline_saga(self) -> None:
        """Verify advancing time expires a deadline-bound saga and aborts it."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(), deadline_tick=1)
        expired = self.sut.advance_tick(2)
        self.assertEqual(expired, (_saga_id("saga-1"),))
        self.assertEqual(self.sut.current_tick(), 2)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-1")), saga_coord.SagaStatus.COMPENSATED
        )
        self.assertTrue(self._journal().is_terminal("saga-1"))

    def test_recover_completed_saga_returns_completed(self) -> None:
        """Verify recovering a completed saga reconciles to the completed status."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(
            self.sut.recover_saga(_saga_id("saga-1")),
            saga_coord.SagaStatus.COMPLETED,
        )

    def test_recover_saga_unknown_raises(self) -> None:
        """Verify recovering an unknown saga raises UnknownSagaError."""
        with self.assertRaises(saga_coord.UnknownSagaError):
            self.sut.recover_saga(_saga_id("saga-missing"))

    def test_recover_saga_journal_failure_raises(self) -> None:
        """Verify a journal read failure during recovery raises CoordinatorIOException."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-read-io", "plan-noop", "key-read-io", _payload())
        with self.assertRaises(saga_coord.CoordinatorIOException):
            self.sut.recover_saga(_saga_id("saga-read-io"))

    def test_submit_batch_empty_raises(self) -> None:
        """Verify an empty saga batch raises InvalidBatchError."""
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(())

    def test_submit_batch_duplicate_saga_id_raises(self) -> None:
        """Verify duplicate saga identifiers in a batch raise InvalidBatchError."""
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-1", "plan-noop", "key-1", _payload()),
            _batch_item("saga-1", "plan-noop", "key-2", _payload()),
        )
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_duplicate_key_raises(self) -> None:
        """Verify duplicate idempotency keys in a batch raise InvalidBatchError."""
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-1", "plan-noop", "key-1", _payload()),
            _batch_item("saga-2", "plan-noop", "key-1", _payload()),
        )
        with self.assertRaises(saga_coord.InvalidBatchError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_unknown_plan_raises(self) -> None:
        """Verify a batch item referencing an unknown plan raises UnknownPlanError."""
        requests = (_batch_item("saga-1", "plan-missing", "key-1", _payload()),)
        with self.assertRaises(saga_coord.UnknownPlanError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_invalid_payload_raises(self) -> None:
        """Verify a batch item with an invalid payload raises InvalidPayloadError."""
        self._register(_plan_noop())
        requests = (_batch_item("saga-1", "plan-noop", "key-1", _payload(amount=0)),)
        with self.assertRaises(saga_coord.InvalidPayloadError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_invalid_dependency_raises(self) -> None:
        """Verify an unknown batch saga dependency raises InvalidSagaDependencyError."""
        self._register(_plan_noop())
        requests = (
            _batch_item(
                "saga-1",
                "plan-noop",
                "key-1",
                _payload(),
                depends_on=("saga-missing",),
            ),
        )
        with self.assertRaises(saga_coord.InvalidSagaDependencyError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_past_deadline_raises(self) -> None:
        """Verify a batch item with a past deadline raises InvalidTickError."""
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-1", "plan-noop", "key-1", _payload(), deadline_tick=0),
        )
        with self.assertRaises(saga_coord.InvalidTickError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_conflicting_key_raises(self) -> None:
        """Verify a batch item conflicting with an existing key raises a conflict error."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload())
        requests = (_batch_item("saga-2", "plan-noop", "key-1", _payload()),)
        with self.assertRaises(saga_coord.IdempotencyConflictError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_quota_exceeded_raises(self) -> None:
        """Verify a batch exceeding aggregate per-account quota raises QuotaExceededError."""
        self._set_limits(10, 1)
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-1", "plan-noop", "key-1", _payload(account="acct-a")),
            _batch_item("saga-2", "plan-noop", "key-2", _payload(account="acct-a")),
        )
        with self.assertRaises(saga_coord.QuotaExceededError):
            self.sut.submit_saga_batch(requests)

    def test_submit_batch_starts_all_in_request_order(self) -> None:
        """Verify a valid batch starts every saga and returns statuses in request order."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-b1", "plan-noop", "key-b1", _payload(account="acct-a")),
            _batch_item("saga-b2", "plan-noop", "key-b2", _payload(account="acct-b")),
        )
        statuses = self.sut.submit_saga_batch(requests)
        self.assertEqual(
            statuses,
            (saga_coord.SagaStatus.PENDING, saga_coord.SagaStatus.PENDING),
        )
        self.assertEqual(
            self.sut.active_saga_ids(), (_saga_id("saga-b1"), _saga_id("saga-b2"))
        )
        self.assertIn(audit_journal.JournalEventKind.SAGA_STARTED, self._kinds("saga-b1"))
        self.assertIn(audit_journal.JournalEventKind.SAGA_STARTED, self._kinds("saga-b2"))

    def test_submit_batch_rolls_back_on_journal_failure(self) -> None:
        """Verify a journal persistence failure rolls back the entire batch."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        requests = (
            _batch_item("saga-batch-ok", "plan-noop", "key-batch-ok", _payload()),
            _batch_item("saga-journal-io", "plan-noop", "key-journal-io", _payload()),
        )
        with self.assertRaises(saga_coord.CoordinatorIOException):
            self.sut.submit_saga_batch(requests)
        self.assertIsNone(self.sut.saga_status(_saga_id("saga-batch-ok")))
        self.assertIsNone(self.sut.saga_status(_saga_id("saga-journal-io")))
        self.assertEqual(self.sut.active_saga_ids(), ())

    def test_step_saga_applies_step_resource_overrides(self) -> None:
        """Verify per-step overrides bind collaborator resources for matching steps."""
        self._set_limits(10, 10)
        self._register(_plan_hold_reserve())
        payload = _payload(
            overrides=(
                _override("step-hold", account="acct-override", amount=250),
                _override("step-reserve", sku="sku-override", quantity=7),
            )
        )
        self._start("saga-1", "plan-hold-reserve", "key-1", payload)
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-override"),
                ledger_vault.CurrencyCode("USD"),
            ),
            750,
        )
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-override")),
            993,
        )
        self.assertEqual(
            self._ledger().available_balance(
                ledger_vault.AccountId("acct-1"), ledger_vault.CurrencyCode("USD")
            ),
            1000,
        )
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-1")), 1000
        )

    def test_step_saga_executes_ready_wave_in_lexicographical_order(self) -> None:
        """Verify a ready wave completes its steps in lexicographical order."""
        self._set_limits(10, 10)
        self._register(_plan_multi_noop())
        self._start("saga-1", "plan-multi-noop", "key-1", _payload())
        self.sut.step_saga(_saga_id("saga-1"))
        self.assertEqual(
            set(self.sut.completed_steps(_saga_id("saga-1"))),
            {_step_id("step-a"), _step_id("step-b"), _step_id("step-c")},
        )
        events = self._journal().read_saga_events("saga-1")
        completion_order = [
            event.step_id
            for event in events
            if event.kind == audit_journal.JournalEventKind.STEP_COMPLETED
        ]
        self.assertEqual(completion_order, ["step-a", "step-b", "step-c"])

    def test_step_saga_dispatches_renew_lease_and_extends_ttl(self) -> None:
        """Verify renew lease steps extend the tracked reservation lease TTL."""
        _RECORDED_LEASE_IDS.clear()
        self._set_limits(10, 10)
        self._register(_plan_renew())
        self._start("saga-1", "plan-renew", "key-1", _payload(ttl_ticks=2))
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(len(_RECORDED_LEASE_IDS), 1)
        lease_id = self._last_lease_id()
        self.assertGreater(self._inventory().lease_ttl(lease_id), 2)
        events = self._journal().read_saga_events("saga-1")
        completed = [
            event.step_id
            for event in events
            if event.kind == audit_journal.JournalEventKind.STEP_COMPLETED
        ]
        self.assertIn("step-renew", completed)

    def test_run_to_completion_admits_queued_saga_on_terminal(self) -> None:
        """Verify a terminal transition admits a queued saga when capacity opens."""
        self._set_limits(1, 10)
        self._register(_plan_noop())
        self._start("saga-1", "plan-noop", "key-1", _payload(account="acct-a"))
        queued = self._start("saga-2", "plan-noop", "key-2", _payload(account="acct-b"))
        self.assertEqual(queued, saga_coord.SagaStatus.QUEUED)
        status = self.sut.run_to_completion(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-2")), saga_coord.SagaStatus.PENDING
        )
        self.assertIn(_saga_id("saga-2"), self.sut.active_saga_ids())

    def test_start_saga_waits_for_incomplete_dependency(self) -> None:
        """Verify a saga waits queued until its cross-saga dependency completes."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-up", "plan-noop", "key-up", _payload(account="acct-up"))
        dependent = self._start(
            "saga-down",
            "plan-noop",
            "key-down",
            _payload(account="acct-down"),
            depends_on=("saga-up",),
        )
        self.assertEqual(dependent, saga_coord.SagaStatus.QUEUED)
        status = self.sut.run_to_completion(_saga_id("saga-up"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-down")),
            saga_coord.SagaStatus.PENDING,
        )

    def test_abort_saga_cascades_to_dependents(self) -> None:
        """Verify aborting a saga cascades an abort to downstream dependents."""
        self._set_limits(10, 10)
        self._register(_plan_noop())
        self._start("saga-up", "plan-noop", "key-up", _payload(account="acct-up"))
        dependent = self._start(
            "saga-down",
            "plan-noop",
            "key-down",
            _payload(account="acct-down"),
            depends_on=("saga-up",),
        )
        self.assertEqual(dependent, saga_coord.SagaStatus.QUEUED)
        aborted = self.sut.abort_saga(_saga_id("saga-up"))
        self.assertEqual(aborted, saga_coord.SagaStatus.COMPENSATED)
        self.assertIn(
            self.sut.saga_status(_saga_id("saga-down")),
            (saga_coord.SagaStatus.COMPENSATED, saga_coord.SagaStatus.FAILED),
        )

    def test_run_to_completion_cascades_abort_to_dependents(self) -> None:
        """Verify a compensated run cascades an abort to downstream dependents."""
        self._set_limits(10, 10)
        self._register(_plan_hold_then_fail())
        self._start(
            "saga-up",
            "plan-hold-fail",
            "key-up",
            _payload(account="acct-up", sku="sku-out-of-stock"),
        )
        dependent = self._start(
            "saga-down",
            "plan-hold-fail",
            "key-down",
            _payload(account="acct-down", sku="sku-out-of-stock"),
            depends_on=("saga-up",),
        )
        self.assertEqual(dependent, saga_coord.SagaStatus.QUEUED)
        status = self.sut.run_to_completion(_saga_id("saga-up"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertIn(
            self.sut.saga_status(_saga_id("saga-down")),
            (saga_coord.SagaStatus.COMPENSATED, saga_coord.SagaStatus.FAILED),
        )

    def test_advance_tick_expires_reservation_lease(self) -> None:
        """Verify an expired reservation lease aborts a pre-pivot saga and cascades."""
        self._set_limits(10, 10)
        self._register(_plan_reserve_tail())
        self._start("saga-up", "plan-reserve-tail", "key-up", _payload(ttl_ticks=1))
        dependent = self._start(
            "saga-down",
            "plan-reserve-tail",
            "key-down",
            _payload(account="acct-down", ttl_ticks=1),
            depends_on=("saga-up",),
        )
        self.assertEqual(dependent, saga_coord.SagaStatus.QUEUED)
        self.sut.step_saga(_saga_id("saga-up"))
        expired = self.sut.advance_tick(2)
        self.assertIn(_saga_id("saga-up"), expired)
        status = self._drive_to_terminal("saga-up")
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-1")), 1000
        )
        self.assertIn(
            self.sut.saga_status(_saga_id("saga-down")),
            (saga_coord.SagaStatus.COMPENSATED, saga_coord.SagaStatus.FAILED),
        )

    def test_advance_tick_expires_post_pivot_lease(self) -> None:
        """Verify an expired reservation lease seals a post-pivot saga failed."""
        self._set_limits(10, 10)
        self._register(_plan_pivot_tail())
        self._start("saga-1", "plan-pivot-tail", "key-1", _payload(ttl_ticks=1))
        self.sut.step_saga(_saga_id("saga-1"))
        self.sut.step_saga(_saga_id("saga-1"))
        expired = self.sut.advance_tick(2)
        self.assertIn(_saga_id("saga-1"), expired)
        self.assertEqual(
            self.sut.saga_status(_saga_id("saga-1")), saga_coord.SagaStatus.FAILED
        )
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-1")), 995
        )

    def test_recover_saga_extends_active_lease(self) -> None:
        """Verify recovery extends an active uncommitted reservation lease."""
        _RECORDED_LEASE_IDS.clear()
        self._set_limits(10, 10)
        self._register(_plan_reserve_tail())
        self._start("saga-1", "plan-reserve-tail", "key-1", _payload(ttl_ticks=2))
        self.sut.step_saga(_saga_id("saga-1"))
        lease_id = self._last_lease_id()
        before = self._inventory().lease_ttl(lease_id)
        status = self.sut.recover_saga(_saga_id("saga-1"))
        after = self._inventory().lease_ttl(lease_id)
        self.assertEqual(status, saga_coord.SagaStatus.COMPLETED)
        self.assertGreater(after, before)

    def test_recover_saga_retries_lease_extension_timeout(self) -> None:
        """Verify recovery retries a timed out lease extension and compensates."""
        self._set_limits(10, 10)
        self._register(_plan_reserve_tail())
        self._start(
            "saga-1",
            "plan-reserve-tail",
            "key-1",
            _payload(sku="sku-timeout", ttl_ticks=2),
        )
        self.sut.step_saga(_saga_id("saga-1"))
        status = self.sut.recover_saga(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.COMPENSATED)
        self.assertEqual(
            self._inventory().available_stock(inventory_lock.SkuId("sku-timeout")), 1000
        )
        self.assertIn(
            audit_journal.JournalEventKind.STEP_FAILED, self._kinds("saga-1")
        )

    def test_recover_saga_seals_failed_for_uncompensated_step_failure(self) -> None:
        """Verify recovery seals failed when a completed step has an unsealed failure."""
        self._set_limits(10, 10)
        self._register(_plan_reserve_tail())
        self._start("saga-1", "plan-reserve-tail", "key-1", _payload(ttl_ticks=2))
        self.sut.step_saga(_saga_id("saga-1"))
        self._journal().append_event(
            "saga-1",
            audit_journal.EventId("evt-step-failed"),
            audit_journal.JournalEventKind.STEP_FAILED,
            "step-reserve",
            "simulated failure",
        )
        status = self.sut.recover_saga(_saga_id("saga-1"))
        self.assertEqual(status, saga_coord.SagaStatus.FAILED)
        self.assertTrue(self._journal().is_terminal("saga-1"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T20:23:35Z
# LAST_CHANGED: 2026-11-19T20:19:49Z
# CHANGES:
# - [2026-11-19T20:15:24Z] [kind:new] [Lines: 4-5, 8-14, 17-216, 325-601, 603-662, 665-708, 722-1273, 1276-1329, 1331-1340, 1369, 1374-1547] Delta: Added lifecycle unit tests with functional AuditJournal, LedgerVault, and InventoryLock fakes covering plan validation, admission, saga execution, compensation, abort, requeue, recovery, ticks, and atomic batches. | Why: Exercise coordinator contracts with collaborator fakes to verify postconditions and contracted error branches.
# - [2026-11-19T20:19:49Z] [kind:fix] [Lines: 15-16, 217-324, 602, 663-664, 709-721, 1274-1275, 1330, 1341-1368, 1370-1373, 1548-1790] Delta: Addressed QA feedback: single-fault requeue retries test, exact COMPENSATING abort/requeue assertions, plus coverage for overrides, wave order, renew TTL, dependency admission, cascade abort, lease expiry, and recovery. | Why: Resolve weakened postconditions, contradictory precondition isolation, and missing coverage.
# COVERAGE_AUDIT: 2026-11-19T20:23:35Z
# QA_AUDIT: 2026-11-19T20:23:21Z
# TEST_REQ_AUDIT: 2026-11-19T20:20:01Z
# --- END AUTOFAB METADATA ---

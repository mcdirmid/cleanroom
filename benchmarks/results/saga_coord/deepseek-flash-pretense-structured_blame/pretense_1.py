# === File: audit_journal_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from operator import attrgetter
from typing import Any, Optional, Tuple
import unittest

from pretense import (
    StateMachine,
    require,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case

from saga_coord_deepseek_flash_1.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
    TerminalSagaError,
)


class AuditJournalStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for AuditJournal."""

    @transition(AuditJournal.append_event)
    def append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        require_arg(
            not self.inner_is_terminal(saga_id)
            or self.inner_event_exists(saga_id, event_id),
            error=TerminalSagaError,
        )  # [slug:audit_journal.append_event.terminal]
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.append_event.io_error]
        before_exists = self.inner_event_exists(saga_id, event_id)
        before_events = self.inner_read_saga_events(saga_id)
        before_count = self.inner_event_count(saga_id)
        before_terminal = self.inner_is_terminal(saga_id)
        ret = self.inner_append_event(saga_id, event_id, kind, step_id, detail)
        after_count = self.inner_event_count(saga_id)
        after_events = self.inner_read_saga_events(saga_id)
        if before_exists:
            assert ret in before_events  # [slug:audit_journal.append_event.idempotent]
            assert after_count == before_count
        else:
            assert ret in after_events  # [slug:audit_journal.append_event.appended]
            assert after_count == before_count + 1
            assert ret.seq == before_count + 1
        with whenRaised(JournalIOException):
            assert self.inner_event_count(saga_id) == before_count
            assert self.inner_read_saga_events(saga_id) == before_events
            assert self.inner_is_terminal(saga_id) == before_terminal
        return ret

    @transition(AuditJournal.read_saga_events)
    def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.read_saga_events.io_error]
        ret = self.inner_read_saga_events(saga_id)
        event_total = self.inner_event_count(saga_id)
        ordered = tuple(sorted(ret, key=attrgetter("seq")))
        membership = all(event.saga_id == saga_id for event in ret)
        assert ret == ordered  # [slug:audit_journal.read_saga_events.ordered]
        assert len(ret) == event_total
        assert membership
        return ret

    @transition(AuditJournal.mark_terminal)
    def mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        require_arg(
            not self.inner_is_terminal(saga_id)
            or self.inner_event_exists(saga_id, event_id),
            error=TerminalSagaError,
        )  # [slug:audit_journal.mark_terminal.already_terminal]
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.mark_terminal.io_error]
        before_exists = self.inner_event_exists(saga_id, event_id)
        before_events = self.inner_read_saga_events(saga_id)
        before_count = self.inner_event_count(saga_id)
        before_terminal = self.inner_is_terminal(saga_id)
        ret = self.inner_mark_terminal(saga_id, event_id, detail)
        after_count = self.inner_event_count(saga_id)
        after_terminal = self.inner_is_terminal(saga_id)
        after_events = self.inner_read_saga_events(saga_id)
        if before_exists:
            assert ret in before_events  # [slug:audit_journal.mark_terminal.idempotent]
            assert after_count == before_count
        else:
            assert ret in after_events  # [slug:audit_journal.mark_terminal.sealed]
            assert ret.kind == JournalEventKind.SAGA_TERMINATED
            assert after_count == before_count + 1
            assert ret.seq == before_count + 1
            assert after_terminal
        with whenRaised(JournalIOException):
            assert self.inner_event_count(saga_id) == before_count
            assert self.inner_is_terminal(saga_id) == before_terminal
            assert self.inner_read_saga_events(saga_id) == before_events
        return ret

    def inner_append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent: ...

    def inner_read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]: ...

    def inner_mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent: ...

    def inner_event_count(self, saga_id: str) -> int: ...

    def inner_is_terminal(self, saga_id: str) -> bool: ...

    def inner_event_exists(self, saga_id: str, event_id: EventId) -> bool: ...

    def inner_is_writable(self) -> bool: ...


@dataclass
class AuditJournalState:
    """Model state owned exclusively by AuditJournalFakeStateMachine."""

    writable: bool = True
    events: dict[str, list[JournalEvent]] = field(default_factory=dict)
    terminal: set[str] = field(default_factory=set)


class AuditJournalFakeStateMachine(AuditJournalStateMachine):
    """Stateful in-memory fake for AuditJournal."""

    def __init__(
        self,
        state: Optional[AuditJournalState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state or self.make_initial_state(), singletons=singletons)

    def make_initial_state(self) -> AuditJournalState:
        return AuditJournalState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        started = JournalEvent(
            event_id=EventId("saga-1-started"),
            saga_id="saga-1",
            seq=1,
            kind=JournalEventKind.SAGA_STARTED,
            step_id="",
            detail="started",
        )
        completed = JournalEvent(
            event_id=EventId("saga-1-step-1"),
            saga_id="saga-1",
            seq=2,
            kind=JournalEventKind.STEP_COMPLETED,
            step_id="step-1",
            detail="completed",
        )
        self.state.writable = True
        self.state.events = {"saga-1": [started, completed], "saga-2": []}
        self.state.terminal = set()

    def inner_append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        events = self.state.events.setdefault(saga_id, [])
        for event in events:
            if event.event_id == event_id:
                return event
        appended = JournalEvent(
            event_id=event_id,
            saga_id=saga_id,
            seq=len(events) + 1,
            kind=kind,
            step_id=step_id,
            detail=detail,
        )
        events.append(appended)
        return appended

    def inner_read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        events = self.state.events.get(saga_id, [])
        return tuple(sorted(events, key=attrgetter("seq")))

    def inner_mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        events = self.state.events.setdefault(saga_id, [])
        for event in events:
            if event.event_id == event_id:
                return event
        sealed = JournalEvent(
            event_id=event_id,
            saga_id=saga_id,
            seq=len(events) + 1,
            kind=JournalEventKind.SAGA_TERMINATED,
            step_id="",
            detail=detail,
        )
        events.append(sealed)
        self.state.terminal.add(saga_id)
        return sealed

    def inner_event_count(self, saga_id: str) -> int:
        return len(self.state.events.get(saga_id, []))

    def inner_is_terminal(self, saga_id: str) -> bool:
        return saga_id in self.state.terminal

    def inner_event_exists(self, saga_id: str, event_id: EventId) -> bool:
        for event in self.state.events.get(saga_id, []):
            if event.event_id == event_id:
                return True
        return False

    def inner_is_writable(self) -> bool:
        return self.state.writable


FakeAuditJournal = synthesize_fake(AuditJournalFakeStateMachine)


def make_audit_journal_fake(state: Optional[AuditJournalState] = None) -> Any:
    return FakeAuditJournal(state=state)


FakeAuditJournalFuzzTest = compile_hypothesis_test_case(
    AuditJournalFakeStateMachine,
    name="FakeAuditJournalFuzzTest",
)


class TestAuditJournalFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches not covered by fuzzing."""

    def setUp(self) -> None:
        self.fake = make_audit_journal_fake()

    def test_append_event_idempotent(self) -> None:
        first = self.fake.append_event(
            "saga-2",
            EventId("evt-a"),
            JournalEventKind.SAGA_STARTED,
            "",
            "started",
        )
        second = self.fake.append_event(
            "saga-2",
            EventId("evt-a"),
            JournalEventKind.SAGA_STARTED,
            "",
            "started",
        )
        self.assertEqual(second, first)
        self.assertEqual(len(self.fake.read_saga_events("saga-2")), 1)

    def test_mark_terminal_seals_saga(self) -> None:
        event = self.fake.mark_terminal("saga-1", EventId("saga-1-done"), "done")
        self.assertEqual(event.kind, JournalEventKind.SAGA_TERMINATED)
        events = self.fake.read_saga_events("saga-1")
        self.assertEqual(events[-1], event)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:40:17Z
# LAST_CHANGED: 2026-11-19T21:40:12Z
# CHANGES:
# - [2026-11-19T21:31:17Z] [kind:new] [Lines: 4-5, 18-70, 72, 74, 77-104, 106-292, del@10, del@13, del@14, del@15] Delta: Implement AuditJournal interface fake state machine with append/read/mark_terminal transitions, idempotency, terminal guard, and fuzz test. | Why: Provides pretense contract model for append-only idempotent audit journal.
# - [2026-11-19T21:40:12Z] [kind:fix] [Lines: 71, 73, 75-76, 105] Delta: Enforce read completeness via event_count/membership assertions and assert SAGA_TERMINATED kind in mark_terminal sealed branch. | Why: Resolves pretense_spec_qa weakened-postcondition feedback.
# PRE_REQ_AUDIT: 2026-11-19T21:40:17Z
# --- END AUTOFAB METADATA ---


# === File: inventory_lock_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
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

from saga_coord_deepseek_flash_1.parts.saga_coord.lib.inventory_lock import (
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


class InventoryLockStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for InventoryLock."""

    @transition(InventoryLock.reserve)
    def reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        valid(sku, lambda: ("sku-1", "sku-2"))
        valid(quantity, lambda: (1, 2, 5))
        invalid(quantity, lambda: (0, -1))
        valid(ttl_ticks, lambda: (1, 5))
        invalid(ttl_ticks, lambda: (0, -1))
        require_arg(quantity > 0, error=InvalidQuantityError)  # [slug:inventory_lock.reserve.invalid_quantity]
        require_arg(ttl_ticks > 0, error=InvalidQuantityError)
        require_arg(self.inner_lease_exists(lease_id) is False, error=DuplicateLeaseError)  # [slug:inventory_lock.reserve.duplicate_lease]
        require_arg(
            self.inner_available_stock(sku) >= quantity,
            error=OutOfStockError,
        )  # [slug:inventory_lock.reserve.out_of_stock]
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.reserve.timeout]
        stock_before = self.inner_available_stock(sku)
        exists_before = self.inner_lease_exists(lease_id)
        ret = self.inner_reserve(lease_id, sku, quantity, ttl_ticks)
        stock_after = self.inner_available_stock(sku)
        exists_after = self.inner_lease_exists(lease_id)
        status_after = self.inner_lease_status(lease_id)
        quantity_after = self.inner_lease_quantity(lease_id)
        assert stock_after == stock_before - quantity  # [slug:inventory_lock.reserve.reserved]
        assert exists_after
        assert exists_after != exists_before
        assert status_after == LeaseStatus.RESERVED
        assert quantity_after == quantity
        assert ret.status == LeaseStatus.RESERVED  # [slug:inventory_lock.reserve.return]
        assert ret.lease_id == lease_id
        assert ret.sku == sku
        assert ret.quantity == quantity
        assert ret.ttl_ticks == ttl_ticks
        with whenRaised(LockTimeoutException):
            assert self.inner_available_stock(sku) == stock_before
            assert self.inner_lease_exists(lease_id) is False
        return ret

    @transition(InventoryLock.commit)
    def commit(self, lease_id: LeaseId) -> LeaseRecord:
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.commit.unknown_lease]
        require_arg(
            self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED,
            error=LeaseExpiredError,
        )  # [slug:inventory_lock.commit.expired]
        require_arg(
            self.inner_lease_status(lease_id) == LeaseStatus.RESERVED,
            error=InvalidLeaseStateError,
        )  # [slug:inventory_lock.commit.invalid_state]
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.commit.timeout]
        status_before = self.inner_lease_status(lease_id)
        ret = self.inner_commit(lease_id)
        status_after = self.inner_lease_status(lease_id)
        assert status_after == LeaseStatus.COMMITTED  # [slug:inventory_lock.commit.committed]
        assert ret.status == LeaseStatus.COMMITTED
        assert ret.lease_id == lease_id
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_status(lease_id) == status_before
        return ret

    @transition(InventoryLock.release)
    def release(self, lease_id: LeaseId) -> LeaseRecord:
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.release.unknown_lease]
        require_arg(
            self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED,
            error=LeaseExpiredError,
        )  # [slug:inventory_lock.release.expired]
        require_arg(
            self.inner_lease_status(lease_id) == LeaseStatus.RESERVED,
            error=InvalidLeaseStateError,
        )  # [slug:inventory_lock.release.invalid_state]
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.release.timeout]
        status_before = self.inner_lease_status(lease_id)
        sku_before = self.inner_lease_sku(lease_id)
        quantity_before = self.inner_lease_quantity(lease_id)
        stock_before = self.inner_available_stock(sku_before)
        ret = self.inner_release(lease_id)
        status_after = self.inner_lease_status(lease_id)
        stock_after = self.inner_available_stock(ret.sku)
        assert ret.sku == sku_before
        assert status_after == LeaseStatus.RELEASED  # [slug:inventory_lock.release.released]
        assert stock_after == stock_before + quantity_before
        assert ret.status == LeaseStatus.RELEASED  # [slug:inventory_lock.release.return]
        assert ret.lease_id == lease_id
        assert ret.quantity == quantity_before
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_status(lease_id) == status_before
            assert self.inner_available_stock(sku_before) == stock_before
        return ret

    @transition(InventoryLock.extend_lease)
    def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        valid(extra_ticks, lambda: (1, 3))
        invalid(extra_ticks, lambda: (0, -1))
        require_arg(extra_ticks > 0, error=InvalidQuantityError)  # [slug:inventory_lock.extend_lease.invalid_quantity]
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.extend_lease.unknown_lease]
        require_arg(
            self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED,
            error=LeaseExpiredError,
        )  # [slug:inventory_lock.extend_lease.expired]
        require_arg(
            self.inner_lease_status(lease_id) == LeaseStatus.RESERVED,
            error=InvalidLeaseStateError,
        )  # [slug:inventory_lock.extend_lease.invalid_state]
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.extend_lease.timeout]
        ttl_before = self.inner_lease_ttl(lease_id)
        ret = self.inner_extend_lease(lease_id, extra_ticks)
        ttl_after = self.inner_lease_ttl(lease_id)
        assert ttl_after == ttl_before + extra_ticks  # [slug:inventory_lock.extend_lease.extended]
        assert ret.ttl_ticks == ttl_after
        assert ret.lease_id == lease_id
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_ttl(lease_id) == ttl_before
        return ret

    def inner_reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord: ...

    def inner_commit(self, lease_id: LeaseId) -> LeaseRecord: ...

    def inner_release(self, lease_id: LeaseId) -> LeaseRecord: ...

    def inner_extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord: ...

    def inner_available_stock(self, sku: SkuId) -> int: ...

    def inner_lease_exists(self, lease_id: LeaseId) -> bool: ...

    def inner_lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]: ...

    def inner_lease_sku(self, lease_id: LeaseId) -> SkuId: ...

    def inner_lease_quantity(self, lease_id: LeaseId) -> int: ...

    def inner_lease_ttl(self, lease_id: LeaseId) -> int: ...

    def inner_is_healthy(self) -> bool: ...


@dataclass
class InventoryLockState:
    """Model state owned exclusively by InventoryLockFakeStateMachine."""

    healthy: bool = True
    stock: dict[str, int] = field(default_factory=dict)
    leases: dict[str, LeaseRecord] = field(default_factory=dict)


class InventoryLockFakeStateMachine(InventoryLockStateMachine):
    """Stateful in-memory fake for InventoryLock."""

    def __init__(
        self,
        state: Optional[InventoryLockState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state, singletons=singletons)

    def make_initial_state(self) -> InventoryLockState:
        return InventoryLockState(
            healthy=True,
            stock={"sku-1": 100, "sku-2": 40},
            leases={
                "lease-seed": LeaseRecord(
                    lease_id=LeaseId("lease-seed"),
                    sku=SkuId("sku-1"),
                    quantity=3,
                    ttl_ticks=5,
                    status=LeaseStatus.RESERVED,
                ),
                "lease-committed": LeaseRecord(
                    lease_id=LeaseId("lease-committed"),
                    sku=SkuId("sku-1"),
                    quantity=2,
                    ttl_ticks=4,
                    status=LeaseStatus.COMMITTED,
                ),
            },
        )

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state = self.make_initial_state()

    def inner_reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        if lease_id in self.state.leases:
            return self.state.leases[lease_id]
        self.state.stock[sku] = self.state.stock.get(sku, 0) - quantity
        record = LeaseRecord(
            lease_id=lease_id,
            sku=sku,
            quantity=quantity,
            ttl_ticks=ttl_ticks,
            status=LeaseStatus.RESERVED,
        )
        self.state.leases[lease_id] = record
        return record

    def inner_commit(self, lease_id: LeaseId) -> LeaseRecord:
        record = self.state.leases[lease_id]
        updated = LeaseRecord(
            lease_id=record.lease_id,
            sku=record.sku,
            quantity=record.quantity,
            ttl_ticks=record.ttl_ticks,
            status=LeaseStatus.COMMITTED,
        )
        self.state.leases[lease_id] = updated
        return updated

    def inner_release(self, lease_id: LeaseId) -> LeaseRecord:
        record = self.state.leases[lease_id]
        self.state.stock[record.sku] = self.state.stock.get(record.sku, 0) + record.quantity
        updated = LeaseRecord(
            lease_id=record.lease_id,
            sku=record.sku,
            quantity=record.quantity,
            ttl_ticks=record.ttl_ticks,
            status=LeaseStatus.RELEASED,
        )
        self.state.leases[lease_id] = updated
        return updated

    def inner_extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        record = self.state.leases[lease_id]
        updated = LeaseRecord(
            lease_id=record.lease_id,
            sku=record.sku,
            quantity=record.quantity,
            ttl_ticks=record.ttl_ticks + extra_ticks,
            status=record.status,
        )
        self.state.leases[lease_id] = updated
        return updated

    def inner_available_stock(self, sku: SkuId) -> int:
        return self.state.stock.get(sku, 0)

    def inner_lease_exists(self, lease_id: LeaseId) -> bool:
        return lease_id in self.state.leases

    def inner_lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        record = self.state.leases.get(lease_id)
        return record.status if record is not None else None

    def inner_lease_sku(self, lease_id: LeaseId) -> SkuId:
        record = self.state.leases.get(lease_id)
        return record.sku if record is not None else SkuId("")

    def inner_lease_quantity(self, lease_id: LeaseId) -> int:
        record = self.state.leases.get(lease_id)
        return record.quantity if record is not None else 0

    def inner_lease_ttl(self, lease_id: LeaseId) -> int:
        record = self.state.leases.get(lease_id)
        return record.ttl_ticks if record is not None else 0

    def inner_is_healthy(self) -> bool:
        return self.state.healthy


FakeInventoryLock = synthesize_fake(InventoryLockFakeStateMachine)


def make_inventory_lock_fake(state: Optional[InventoryLockState] = None) -> Any:
    return FakeInventoryLock(state=state)


FakeInventoryLockFuzzTest = compile_hypothesis_test_case(
    InventoryLockFakeStateMachine,
    name="FakeInventoryLockFuzzTest",
)


class TestInventoryLockFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches not covered by fuzzing."""

    def setUp(self) -> None:
        self.fake = make_inventory_lock_fake(
            state=InventoryLockState(stock={"sku-1": 10, "sku-2": 5})
        )

    def test_reserve_then_commit(self) -> None:
        reserved = self.fake.reserve(
            LeaseId("lease-a"),
            SkuId("sku-1"),
            4,
            3,
        )
        self.assertEqual(reserved.status, LeaseStatus.RESERVED)
        committed = self.fake.commit(LeaseId("lease-a"))
        self.assertEqual(committed.status, LeaseStatus.COMMITTED)

    def test_reserve_then_release(self) -> None:
        self.fake.reserve(LeaseId("lease-b"), SkuId("sku-2"), 2, 4)
        released = self.fake.release(LeaseId("lease-b"))
        self.assertEqual(released.status, LeaseStatus.RELEASED)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:40:43Z
# LAST_CHANGED: 2026-11-19T21:40:21Z
# CHANGES:
# - [2026-11-19T21:32:48Z] [kind:new] [Lines: 4, 18-115, 117, 119-121, 123, 125-129, 131-176, 179-298, 303-350, del@10, del@12, del@13] Delta: Implement InventoryLock interface fake with reserve/commit/release/extend_lease transitions, error guards, stock/lease state, and fuzz test. | Why: Provides pretense contract model for sharded SKU reservation leases.
# - [2026-11-19T21:40:21Z] [kind:fix] [Lines: 116, 118, 122, 124, 130, 177-178, 299-302] Delta: Capture lease sku and pre-release stock to assert exact stock restoration and timeout stock invariance. | Why: Resolves pretense_spec_qa weakened-postcondition feedback.
# PRE_REQ_AUDIT: 2026-11-19T21:40:43Z
# --- END AUTOFAB METADATA ---


# === File: ledger_vault_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
import unittest

from pretense import (
    StateMachine,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case

from saga_coord_deepseek_flash_1.parts.saga_coord.lib.ledger_vault import (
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


class LedgerVaultStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for LedgerVault."""

    @transition(LedgerVault.hold)
    def hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        require_arg(amount > 0, error=InvalidAmountError)  # [slug:ledger_vault.hold.invalid_amount]
        require_arg(self.inner_hold_exists(hold_id) is False, error=DuplicateHoldError)  # [slug:ledger_vault.hold.duplicate_hold]
        require_arg(
            self.inner_available_balance(account_id, currency) >= amount,
            error=InsufficientFundsError,
        )  # [slug:ledger_vault.hold.insufficient_funds]
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.hold.unavailable]
        balance_before = self.inner_available_balance(account_id, currency)
        exists_before = self.inner_hold_exists(hold_id)
        total_before = self.inner_total_holds()
        ret = self.inner_hold(hold_id, account_id, currency, amount)
        balance_after = self.inner_available_balance(account_id, currency)
        exists_after = self.inner_hold_exists(hold_id)
        status_after = self.inner_hold_status(hold_id)
        held_after = self.inner_held_amount(hold_id)
        total_after = self.inner_total_holds()
        assert balance_after == balance_before - amount  # [slug:ledger_vault.hold.held]
        assert exists_after
        assert exists_after != exists_before
        assert status_after == HoldStatus.HELD
        assert held_after == amount
        assert total_after == total_before + 1
        assert ret.status == HoldStatus.HELD  # [slug:ledger_vault.hold.return]
        assert ret.hold_id == hold_id
        assert ret.account_id == account_id
        assert ret.currency == currency
        assert ret.amount == amount
        with whenRaised(VaultUnavailableException):
            assert self.inner_available_balance(account_id, currency) == balance_before
            assert self.inner_hold_exists(hold_id) is False
        return ret

    @transition(LedgerVault.capture)
    def capture(self, hold_id: HoldId) -> HoldRecord:
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.capture.unknown_hold]
        require_arg(
            self.inner_hold_status(hold_id) != HoldStatus.EXPIRED,
            error=HoldExpiredError,
        )  # [slug:ledger_vault.capture.expired]
        require_arg(
            self.inner_hold_status(hold_id) == HoldStatus.HELD,
            error=InvalidHoldStateError,
        )  # [slug:ledger_vault.capture.invalid_state]
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.capture.unavailable]
        status_before = self.inner_hold_status(hold_id)
        ret = self.inner_capture(hold_id)
        status_after = self.inner_hold_status(hold_id)
        assert status_after == HoldStatus.CAPTURED  # [slug:ledger_vault.capture.captured]
        assert ret.status == HoldStatus.CAPTURED
        assert ret.hold_id == hold_id
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == status_before
        return ret

    @transition(LedgerVault.release)
    def release(self, hold_id: HoldId) -> HoldRecord:
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.release.unknown_hold]
        require_arg(
            self.inner_hold_status(hold_id) != HoldStatus.EXPIRED,
            error=HoldExpiredError,
        )  # [slug:ledger_vault.release.expired]
        require_arg(
            self.inner_hold_status(hold_id) == HoldStatus.HELD,
            error=InvalidHoldStateError,
        )  # [slug:ledger_vault.release.invalid_state]
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.release.unavailable]
        status_before = self.inner_hold_status(hold_id)
        account_before = self.inner_hold_account(hold_id)
        currency_before = self.inner_hold_currency(hold_id)
        balance_before = self.inner_available_balance(account_before, currency_before)
        held_before = self.inner_held_amount(hold_id)
        ret = self.inner_release(hold_id)
        status_after = self.inner_hold_status(hold_id)
        balance_after = self.inner_available_balance(ret.account_id, ret.currency)
        assert ret.account_id == account_before
        assert ret.currency == currency_before
        assert status_after == HoldStatus.RELEASED  # [slug:ledger_vault.release.released]
        assert balance_after == balance_before + held_before
        assert ret.status == HoldStatus.RELEASED  # [slug:ledger_vault.release.return]
        assert ret.hold_id == hold_id
        assert ret.amount == held_before
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == status_before
            assert self.inner_available_balance(account_before, currency_before) == balance_before
        return ret

    @transition(LedgerVault.refund)
    def refund(self, hold_id: HoldId) -> HoldRecord:
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.refund.unknown_hold]
        require_arg(
            self.inner_hold_status(hold_id) == HoldStatus.CAPTURED,
            error=InvalidHoldStateError,
        )  # [slug:ledger_vault.refund.invalid_state]
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.refund.unavailable]
        status_before = self.inner_hold_status(hold_id)
        account_before = self.inner_hold_account(hold_id)
        currency_before = self.inner_hold_currency(hold_id)
        balance_before = self.inner_available_balance(account_before, currency_before)
        held_before = self.inner_held_amount(hold_id)
        ret = self.inner_refund(hold_id)
        status_after = self.inner_hold_status(hold_id)
        balance_after = self.inner_available_balance(ret.account_id, ret.currency)
        assert ret.account_id == account_before
        assert ret.currency == currency_before
        assert status_after == HoldStatus.REFUNDED  # [slug:ledger_vault.refund.refunded]
        assert balance_after == balance_before + held_before
        assert ret.status == HoldStatus.REFUNDED  # [slug:ledger_vault.refund.return]
        assert ret.hold_id == hold_id
        assert ret.amount == held_before
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == status_before
            assert self.inner_available_balance(account_before, currency_before) == balance_before
        return ret

    def inner_hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord: ...

    def inner_capture(self, hold_id: HoldId) -> HoldRecord: ...

    def inner_release(self, hold_id: HoldId) -> HoldRecord: ...

    def inner_refund(self, hold_id: HoldId) -> HoldRecord: ...

    def inner_available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int: ...

    def inner_hold_exists(self, hold_id: HoldId) -> bool: ...

    def inner_hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]: ...

    def inner_hold_account(self, hold_id: HoldId) -> AccountId: ...

    def inner_hold_currency(self, hold_id: HoldId) -> CurrencyCode: ...

    def inner_held_amount(self, hold_id: HoldId) -> int: ...

    def inner_is_available(self) -> bool: ...

    def inner_total_holds(self) -> int: ...


@dataclass
class LedgerVaultState:
    """Model state owned exclusively by LedgerVaultFakeStateMachine."""

    available: bool = True
    balances: dict[tuple[str, str], int] = field(default_factory=dict)
    holds: dict[str, HoldRecord] = field(default_factory=dict)


class LedgerVaultFakeStateMachine(LedgerVaultStateMachine):
    """Stateful in-memory fake for LedgerVault."""

    def __init__(
        self,
        state: Optional[LedgerVaultState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state, singletons=singletons)

    def make_initial_state(self) -> LedgerVaultState:
        return LedgerVaultState(
            available=True,
            balances={("acct-1", "USD"): 1000, ("acct-2", "EUR"): 500},
            holds={
                "hold-seed": HoldRecord(
                    hold_id=HoldId("hold-seed"),
                    account_id=AccountId("acct-1"),
                    currency=CurrencyCode("USD"),
                    amount=100,
                    status=HoldStatus.HELD,
                ),
                "hold-captured": HoldRecord(
                    hold_id=HoldId("hold-captured"),
                    account_id=AccountId("acct-2"),
                    currency=CurrencyCode("EUR"),
                    amount=50,
                    status=HoldStatus.CAPTURED,
                ),
            },
        )

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state = self.make_initial_state()

    def inner_hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        if hold_id in self.state.holds:
            return self.state.holds[hold_id]
        key = (account_id, currency)
        self.state.balances[key] = self.state.balances.get(key, 0) - amount
        record = HoldRecord(
            hold_id=hold_id,
            account_id=account_id,
            currency=currency,
            amount=amount,
            status=HoldStatus.HELD,
        )
        self.state.holds[hold_id] = record
        return record

    def inner_capture(self, hold_id: HoldId) -> HoldRecord:
        record = self.state.holds[hold_id]
        updated = HoldRecord(
            hold_id=record.hold_id,
            account_id=record.account_id,
            currency=record.currency,
            amount=record.amount,
            status=HoldStatus.CAPTURED,
        )
        self.state.holds[hold_id] = updated
        return updated

    def inner_release(self, hold_id: HoldId) -> HoldRecord:
        record = self.state.holds[hold_id]
        key = (record.account_id, record.currency)
        self.state.balances[key] = self.state.balances.get(key, 0) + record.amount
        updated = HoldRecord(
            hold_id=record.hold_id,
            account_id=record.account_id,
            currency=record.currency,
            amount=record.amount,
            status=HoldStatus.RELEASED,
        )
        self.state.holds[hold_id] = updated
        return updated

    def inner_refund(self, hold_id: HoldId) -> HoldRecord:
        record = self.state.holds[hold_id]
        key = (record.account_id, record.currency)
        self.state.balances[key] = self.state.balances.get(key, 0) + record.amount
        updated = HoldRecord(
            hold_id=record.hold_id,
            account_id=record.account_id,
            currency=record.currency,
            amount=record.amount,
            status=HoldStatus.REFUNDED,
        )
        self.state.holds[hold_id] = updated
        return updated

    def inner_available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
        return self.state.balances.get((account_id, currency), 0)

    def inner_hold_exists(self, hold_id: HoldId) -> bool:
        return hold_id in self.state.holds

    def inner_hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        record = self.state.holds.get(hold_id)
        return record.status if record is not None else None

    def inner_hold_account(self, hold_id: HoldId) -> AccountId:
        record = self.state.holds.get(hold_id)
        return record.account_id if record is not None else AccountId("")

    def inner_hold_currency(self, hold_id: HoldId) -> CurrencyCode:
        record = self.state.holds.get(hold_id)
        return record.currency if record is not None else CurrencyCode("")

    def inner_held_amount(self, hold_id: HoldId) -> int:
        record = self.state.holds.get(hold_id)
        return record.amount if record is not None else 0

    def inner_is_available(self) -> bool:
        return self.state.available

    def inner_total_holds(self) -> int:
        return len(self.state.holds)


FakeLedgerVault = synthesize_fake(LedgerVaultFakeStateMachine)


def make_ledger_vault_fake(state: Optional[LedgerVaultState] = None) -> Any:
    return FakeLedgerVault(state=state)


FakeLedgerVaultFuzzTest = compile_hypothesis_test_case(
    LedgerVaultFakeStateMachine,
    name="FakeLedgerVaultFuzzTest",
)


class TestLedgerVaultFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches not covered by fuzzing."""

    def setUp(self) -> None:
        self.fake = make_ledger_vault_fake(
            state=LedgerVaultState(
                available=True,
                balances={("acct-1", "USD"): 100, ("acct-2", "EUR"): 50},
            )
        )

    def test_hold_then_capture(self) -> None:
        held = self.fake.hold(
            HoldId("hold-a"),
            AccountId("acct-1"),
            CurrencyCode("USD"),
            10,
        )
        self.assertEqual(held.status, HoldStatus.HELD)
        captured = self.fake.capture(HoldId("hold-a"))
        self.assertEqual(captured.status, HoldStatus.CAPTURED)

    def test_hold_then_release(self) -> None:
        self.fake.hold(HoldId("hold-b"), AccountId("acct-2"), CurrencyCode("EUR"), 7)
        released = self.fake.release(HoldId("hold-b"))
        self.assertEqual(released.status, HoldStatus.RELEASED)

    def test_capture_then_refund(self) -> None:
        self.fake.hold(HoldId("hold-c"), AccountId("acct-1"), CurrencyCode("USD"), 4)
        self.fake.capture(HoldId("hold-c"))
        refunded = self.fake.refund(HoldId("hold-c"))
        self.assertEqual(refunded.status, HoldStatus.REFUNDED)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T21:40:43Z
# LAST_CHANGED: 2026-11-19T21:40:30Z
# CHANGES:
# - [2026-11-19T21:33:47Z] [kind:new] [Lines: 4, 16-111, 115-118, 121, 123-127, 129-139, 143-146, 149, 151-155, 157-177, 182-305, 314-369, del@9, del@11, del@12, del@13] Delta: Implement LedgerVault interface fake with hold/capture/release/refund transitions, balance and hold state, error guards, and fuzz test. | Why: Provides pretense contract model for multi-currency escrow ledger vault.
# - [2026-11-19T21:40:30Z] [kind:fix] [Lines: 112-114, 119-120, 122, 128, 140-142, 147-148, 150, 156, 178-181, 306-313] Delta: Capture hold account/currency and pre-restore balance to assert exact balance restoration and timeout balance invariance. | Why: Resolves pretense_spec_qa weakened-postcondition feedback.
# PRE_REQ_AUDIT: 2026-11-19T21:40:43Z
# --- END AUTOFAB METADATA ---


# === File: saga_coord_impl_pretense.py ===
from __future__ import annotations

from typing import Any, Optional, Sequence, Tuple
import unittest
from unittest.mock import MagicMock

import hypothesis
from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)

from saga_coord_deepseek_flash_1.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEventKind,
    JournalIOException,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.lib.inventory_lock import (
    InventoryLock,
    LeaseStatus,
    LockTimeoutException,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.lib.ledger_vault import LedgerVault
from saga_coord_deepseek_flash_1.parts.saga_coord.lib.saga_coord import (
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
    StepResourceOverride,
    StepRole,
    UnknownPlanError,
    UnknownSagaError,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.lib.saga_coord_impl import (
    SagaCoordinatorImpl,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.pretense.audit_journal_pretense import (
    AuditJournalState,
    make_audit_journal_fake,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.pretense.inventory_lock_pretense import (
    InventoryLockState,
    make_inventory_lock_fake,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.pretense.ledger_vault_pretense import (
    LedgerVaultState,
    make_ledger_vault_fake,
)
from saga_coord_deepseek_flash_1.parts.saga_coord.pretense.saga_coord_pretense import (
    SagaCoordinatorStateMachine,
)


def seed_plan(plan_id: PlanId = PlanId("plan-1"), retries: int = 1) -> SagaPlan:
    return SagaPlan(
        plan_id=plan_id,
        steps=(
            SagaStepDef(
                step_id=StepId("reserve"),
                depends_on=(),
                action=StepKind.RESERVE_STOCK,
                compensation=CompensationKind.RELEASE_STOCK,
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("hold"),
                depends_on=(),
                action=StepKind.HOLD_FUNDS,
                compensation=CompensationKind.RELEASE_HOLD,
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("capture"),
                depends_on=(StepId("hold"),),
                action=StepKind.CAPTURE_FUNDS,
                compensation=CompensationKind.REFUND_HOLD,
                target_step=StepId("hold"),
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("commit"),
                depends_on=(StepId("reserve"),),
                action=StepKind.COMMIT_STOCK,
                compensation=CompensationKind.NONE,
                target_step=StepId("reserve"),
                role=StepRole.PIVOT,
            ),
        ),
        max_compensation_retries=retries,
    )


def post_pivot_plan(plan_id: PlanId = PlanId("plan-post-pivot"), retries: int = 1) -> SagaPlan:
    return SagaPlan(
        plan_id=plan_id,
        steps=(
            SagaStepDef(
                step_id=StepId("reserve"),
                depends_on=(),
                action=StepKind.RESERVE_STOCK,
                compensation=CompensationKind.RELEASE_STOCK,
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("pivot"),
                depends_on=(StepId("reserve"),),
                action=StepKind.NOOP,
                compensation=CompensationKind.NONE,
                role=StepRole.PIVOT,
            ),
            SagaStepDef(
                step_id=StepId("renew"),
                depends_on=(StepId("pivot"),),
                action=StepKind.RENEW_LEASE,
                compensation=CompensationKind.NONE,
                target_step=StepId("reserve"),
                role=StepRole.RETRIABLE,
            ),
        ),
        max_compensation_retries=retries,
    )


def seed_payload(
    account_id: str = "acct-1",
    amount: int = 10,
    quantity: int = 2,
    ttl_ticks: int = 5,
) -> SagaPayload:
    return SagaPayload(
        account_id=account_id,
        currency="USD",
        amount=amount,
        sku="sku-1",
        quantity=quantity,
        ttl_ticks=ttl_ticks,
    )


def seed_initial_state() -> Tuple[LedgerVaultState, InventoryLockState, AuditJournalState]:
    ledger = LedgerVaultState(
        available=True,
        balances={("acct-1", "USD"): 100000, ("acct-2", "USD"): 100000},
    )
    inventory = InventoryLockState(healthy=True, stock={"sku-1": 1000, "sku-2": 1000})
    journal = AuditJournalState()
    return ledger, inventory, journal


class SagaCoordinatorImplStateMachine(SagaCoordinatorStateMachine):
    """Implementation binding for SagaCoordinatorImpl."""

    _plans: dict[PlanId, SagaPlan] = {}
    _saga_plan_ids: dict[SagaId, PlanId] = {}
    _saga_payloads: dict[SagaId, SagaPayload] = {}
    _saga_deadlines: dict[SagaId, Optional[int]] = {}
    _saga_keys: dict[SagaId, IdempotencyKey] = {}
    _saga_deps: dict[SagaId, Tuple[SagaId, ...]] = {}
    _saga_priorities: dict[SagaId, int] = {}
    _saga_lease_ttls: dict[SagaId, Optional[int]] = {}
    _saga_isolations: dict[SagaId, IsolationLevel] = {}
    _idempotency_index: dict[IdempotencyKey, SagaId] = {}
    _max_active: Optional[int] = None
    _max_per_account: Optional[int] = None

    def inner_configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        if "_max_active" not in self.__dict__:
            self._max_active = None
            self._max_per_account = None
        before = sut(SagaCoordinatorImpl).active_saga_ids()
        sut(SagaCoordinatorImpl).configure_limits(max_active_sagas, max_per_account_sagas)
        self._max_active = max_active_sagas
        self._max_per_account = max_per_account_sagas
        after = sut(SagaCoordinatorImpl).active_saga_ids()
        assert len(after) >= len(before)

    def inner_register_saga_plan(self, plan: SagaPlan) -> None:
        if "_plans" not in self.__dict__:
            self._plans = {}
        sut(SagaCoordinatorImpl).register_saga_plan(plan)
        self._plans[plan.plan_id] = plan
        assert sut(SagaCoordinatorImpl).plan_exists(plan.plan_id)  # [slug:saga_coord_impl.register_saga_plan.validated]

    def inner_start_saga(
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
        ret = sut(SagaCoordinatorImpl).start_saga(
            saga_id,
            plan_id,
            idempotency_key,
            payload,
            priority,
            depends_on_sagas,
            isolation,
            deadline_tick,
        )
        if "_saga_plan_ids" not in self.__dict__:
            self._saga_plan_ids = {}
            self._saga_payloads = {}
            self._saga_deadlines = {}
            self._saga_keys = {}
            self._saga_deps = {}
            self._saga_priorities = {}
            self._saga_lease_ttls = {}
            self._saga_isolations = {}
            self._idempotency_index = {}
        self._saga_plan_ids[saga_id] = plan_id
        self._saga_payloads[saga_id] = payload
        self._saga_deadlines[saga_id] = deadline_tick
        self._saga_keys[saga_id] = idempotency_key
        self._saga_deps[saga_id] = tuple(depends_on_sagas)
        self._saga_priorities[saga_id] = priority
        self._saga_lease_ttls[saga_id] = None
        self._saga_isolations[saga_id] = isolation
        self._idempotency_index[idempotency_key] = saga_id
        events = sut(AuditJournal).read_saga_events(str(saga_id))
        assert any(event.kind == JournalEventKind.SAGA_STARTED for event in events)  # [slug:saga_coord_impl.start_saga.journal_started]
        return ret

    def inner_step_saga(self, saga_id: SagaId) -> SagaStatus:
        ret = sut(SagaCoordinatorImpl).step_saga(saga_id)
        plan_id = self._saga_plan_ids.get(saga_id)
        plan = self._plans.get(plan_id) if plan_id is not None else None
        payload = self._saga_payloads.get(saga_id)
        if plan is not None and payload is not None:
            if "_saga_lease_ttls" not in self.__dict__:
                self._saga_lease_ttls = {}
            completed = set(sut(SagaCoordinatorImpl).completed_steps(saga_id))
            committed = any(
                step.action == StepKind.COMMIT_STOCK and step.step_id in completed
                for step in plan.steps
            )
            reserved = any(
                step.action == StepKind.RESERVE_STOCK and step.step_id in completed
                for step in plan.steps
            )
            if committed:
                self._saga_lease_ttls[saga_id] = None
            elif reserved and self._saga_lease_ttls.get(saga_id) is None:
                self._saga_lease_ttls[saga_id] = payload.ttl_ticks
        return ret

    def inner_run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        return sut(SagaCoordinatorImpl).run_to_completion(saga_id)

    def inner_abort_saga(self, saga_id: SagaId) -> SagaStatus:
        return sut(SagaCoordinatorImpl).abort_saga(saga_id)

    def inner_requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        return sut(SagaCoordinatorImpl).requeue_failed_saga(saga_id, extra_retries)

    def inner_advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        ret = sut(SagaCoordinatorImpl).advance_tick(ticks)
        if "_saga_lease_ttls" not in self.__dict__:
            self._saga_lease_ttls = {}
        for saga_id in list(self._saga_lease_ttls):
            ttl = self._saga_lease_ttls[saga_id]
            if ttl is not None:
                remaining = ttl - ticks
                self._saga_lease_ttls[saga_id] = remaining if remaining > 0 else None
        return ret

    def inner_recover_saga(self, saga_id: SagaId) -> SagaStatus:
        return sut(SagaCoordinatorImpl).recover_saga(saga_id)

    def inner_submit_saga_batch(self, requests: Sequence[SagaBatchItem]) -> Tuple[SagaStatus, ...]:
        ret = sut(SagaCoordinatorImpl).submit_saga_batch(requests)
        if "_saga_plan_ids" not in self.__dict__:
            self._saga_plan_ids = {}
            self._saga_payloads = {}
            self._saga_deadlines = {}
            self._saga_keys = {}
            self._saga_deps = {}
            self._saga_priorities = {}
            self._saga_lease_ttls = {}
            self._saga_isolations = {}
            self._idempotency_index = {}
        for request in requests:
            self._saga_plan_ids[request.saga_id] = request.plan_id
            self._saga_payloads[request.saga_id] = request.payload
            self._saga_deadlines[request.saga_id] = request.deadline_tick
            self._saga_keys[request.saga_id] = request.idempotency_key
            self._saga_deps[request.saga_id] = tuple(request.depends_on_sagas)
            self._saga_priorities[request.saga_id] = request.priority
            self._saga_lease_ttls[request.saga_id] = None
            self._saga_isolations[request.saga_id] = request.isolation
            self._idempotency_index[request.idempotency_key] = request.saga_id
        return ret

    def inner_saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        return sut(SagaCoordinatorImpl).saga_status(saga_id)

    def inner_saga_idempotency_key(self, saga_id: SagaId) -> Optional[IdempotencyKey]:
        return self._saga_keys.get(saga_id)

    def inner_idempotency_saga_id(self, idempotency_key: IdempotencyKey) -> Optional[SagaId]:
        return self._idempotency_index.get(idempotency_key)

    def inner_saga_plan_id(self, saga_id: SagaId) -> Optional[PlanId]:
        return self._saga_plan_ids.get(saga_id)

    def inner_saga_payload(self, saga_id: SagaId) -> Optional[SagaPayload]:
        return self._saga_payloads.get(saga_id)

    def inner_saga_deadline(self, saga_id: SagaId) -> Optional[int]:
        return self._saga_deadlines.get(saga_id)

    def inner_saga_lease_ttl(self, saga_id: SagaId) -> Optional[int]:
        return self._saga_lease_ttls.get(saga_id)

    def inner_account_saga_count(self, account_id: str) -> int:
        count = 0
        for saga_id in sut(SagaCoordinatorImpl).active_saga_ids():
            payload = self._saga_payloads.get(saga_id)
            if payload is not None and payload.account_id == account_id:
                count += 1
        return count

    def inner_max_active_sagas(self) -> int:
        return self._max_active if self._max_active is not None else 1000000

    def inner_max_per_account_sagas(self) -> int:
        return self._max_per_account if self._max_per_account is not None else 1000000

    def inner_pivot_completed(self, saga_id: SagaId) -> bool:
        plan_id = self._saga_plan_ids.get(saga_id)
        plan = self._plans.get(plan_id) if plan_id is not None else None
        if plan is None:
            return False
        completed = set(sut(SagaCoordinatorImpl).completed_steps(saga_id))
        for step in plan.steps:
            if step.role == StepRole.PIVOT and step.step_id in completed:
                return True
        return False

    def inner_is_persistent(self) -> bool:
        journal = sut(AuditJournal)
        state = getattr(journal, "state", None)
        writable = getattr(state, "writable", True)
        return bool(writable)

    def inner_completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        return sut(SagaCoordinatorImpl).completed_steps(saga_id)

    def inner_compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        return sut(SagaCoordinatorImpl).compensated_steps(saga_id)

    def inner_active_saga_ids(self) -> Tuple[SagaId, ...]:
        return sut(SagaCoordinatorImpl).active_saga_ids()

    def inner_queued_saga_ids(self) -> Tuple[SagaId, ...]:
        return sut(SagaCoordinatorImpl).queued_saga_ids()

    def inner_queued_admissible_ids(self, max_active_sagas: int, max_per_account_sagas: int) -> Tuple[SagaId, ...]:
        """Return the queued SagaIds the SUT admits under the requested limits, in admission order."""
        active_ids = sut(SagaCoordinatorImpl).active_saga_ids()
        capacity = max(0, max_active_sagas - len(active_ids))
        account_counts: dict[str, int] = {}
        for saga_id in active_ids:
            payload = self._saga_payloads.get(saga_id)
            if payload is not None:
                account_counts[payload.account_id] = account_counts.get(payload.account_id, 0) + 1
        locked = set(self.inner_locked_resources())
        admitted: list[SagaId] = []
        for saga_id in sut(SagaCoordinatorImpl).queued_saga_ids():
            if len(admitted) >= capacity:
                break
            deps_completed = True
            for dep in self._saga_deps.get(saga_id, ()):
                if sut(SagaCoordinatorImpl).saga_status(dep) != SagaStatus.COMPLETED:
                    deps_completed = False
                    break
            if not deps_completed:
                continue
            payload = self._saga_payloads.get(saga_id)
            account_id = payload.account_id if payload is not None else ""
            if account_counts.get(account_id, 0) >= max_per_account_sagas:
                continue
            resources: Tuple[str, ...] = ()
            if payload is not None and self._saga_isolations.get(saga_id) == IsolationLevel.SERIALIZABLE:
                resources = tuple(sorted({payload.account_id, payload.currency, payload.sku}))
                if set(resources) & locked:
                    continue
            account_counts[account_id] = account_counts.get(account_id, 0) + 1
            if resources:
                locked.update(resources)
            admitted.append(saga_id)
        return tuple(admitted)

    def inner_plan_exists(self, plan_id: PlanId) -> bool:
        return sut(SagaCoordinatorImpl).plan_exists(plan_id)

    def inner_current_tick(self) -> int:
        return sut(SagaCoordinatorImpl).current_tick()

    def inner_locked_resources(self) -> Tuple[str, ...]:
        resources: set[str] = set()
        for lock in sut(SagaCoordinatorImpl).locked_resources():
            parts = lock.split(":")
            if parts[0] == "account" and len(parts) >= 2:
                resources.add(parts[1])
                if len(parts) >= 3:
                    resources.add(parts[2])
            elif parts[0] in ("sku", "currency", "amount") and len(parts) >= 2:
                resources.add(parts[1])
            else:
                resources.add(lock)
        return tuple(sorted(resources))


def make_sut() -> dict[type[Any], Any]:
    ledger = make_ledger_vault_fake()
    inventory = make_inventory_lock_fake()
    journal = make_audit_journal_fake()
    registry = LifecycleRegistry()
    registry.register_instance(ledger, keys=[LedgerVault], tier=system)
    registry.register_instance(inventory, keys=[InventoryLock], tier=system)
    registry.register_instance(journal, keys=[AuditJournal], tier=system)
    registry.register_singleton(SagaCoordinatorImpl)
    enter_phase(system, registry=registry).__enter__()
    coordinator = get_singleton(SagaCoordinator)
    return {
        SagaCoordinator: coordinator,
        SagaCoordinatorImpl: coordinator,
        LedgerVault: ledger,
        InventoryLock: inventory,
        AuditJournal: journal,
    }


SagaCoordinatorImplFuzzTest = compile_hypothesis_test_case(
    SagaCoordinatorImplStateMachine,
    sut_factory=make_sut,
    settings=hypothesis.settings(stateful_step_count=1),
    name="SagaCoordinatorImplFuzzTest",
)


class TestSagaCoordinatorImplReal(LifecycleTestCase):
    """Fixed implementation tests covering the impl-only delegation facets."""

    target = SagaCoordinatorImpl

    def setUp(self) -> None:
        super().setUp()
        self.plan = seed_plan()
        self.no_retry_plan = seed_plan(PlanId("plan-no-retry"), 0)
        self.ledger_state, self.inventory_state, self.journal_state = seed_initial_state()
        self.ledger = make_ledger_vault_fake(state=self.ledger_state)
        self.inventory = make_inventory_lock_fake(state=self.inventory_state)
        self.journal = make_audit_journal_fake(state=self.journal_state)
        self.register_mock(self.ledger, key=LedgerVault)
        self.register_mock(self.inventory, key=InventoryLock)
        self.register_mock(self.journal, key=AuditJournal)
        self.sm = SagaCoordinatorImplStateMachine(
            singletons={
                SagaCoordinatorImpl: self.sut,
                SagaCoordinator: self.sut,
                LedgerVault: self.ledger,
                InventoryLock: self.inventory,
                AuditJournal: self.journal,
            }
        )
        self.checked = self.sm.as_checked(SagaCoordinator, self.sut)
        self.checked.register_saga_plan(self.plan)
        self.checked.register_saga_plan(self.no_retry_plan)

    def inject_journal_unwritable(self) -> None:
        state = AuditJournalState(
            writable=False,
            events={saga_id: list(events) for saga_id, events in self.journal_state.events.items()},
            terminal=set(self.journal_state.terminal),
        )
        self.journal_state = state
        self.journal = make_audit_journal_fake(state=state)
        self.register_mock(self.journal, key=AuditJournal)
        self.sm.bind_singleton(AuditJournal, self.journal)

    def start_saga(
        self,
        saga_id: str,
        plan_id: PlanId = PlanId("plan-1"),
        idempotency_key: Optional[str] = None,
        account_id: str = "acct-1",
        deadline_tick: Optional[int] = None,
        depends_on: Tuple[SagaId, ...] = (),
        isolation: IsolationLevel = IsolationLevel.READ_COMMITTED,
        payload: Optional[SagaPayload] = None,
        priority: int = 0,
    ) -> SagaStatus:
        key = idempotency_key if idempotency_key is not None else "key-" + saga_id
        body = payload if payload is not None else seed_payload(account_id=account_id)
        return self.checked.start_saga(
            SagaId(saga_id),
            plan_id,
            IdempotencyKey(key),
            body,
            priority,
            depends_on,
            isolation,
            deadline_tick,
        )

    def test_register_plan_stores_validated_plan(self) -> None:
        self.checked.register_saga_plan(seed_plan(PlanId("plan-registered")))
        assert self.checked.plan_exists(PlanId("plan-registered"))  # [slug:saga_coord_impl.valid_plans]

    def test_start_saga_records_started_event(self) -> None:
        self.start_saga("saga-start")
        events = self.journal.read_saga_events("saga-start")
        assert any(event.kind == JournalEventKind.SAGA_STARTED for event in events)

    def test_start_saga_is_idempotent(self) -> None:
        first = self.start_saga("saga-idem", idempotency_key="key-idem")
        second = self.start_saga("saga-idem", idempotency_key="key-idem")
        assert first == second  # [slug:saga_coord_impl.unique_idempotency]

    def test_configure_limits_admits_queued_saga(self) -> None:
        self.checked.configure_limits(1, 8)
        self.start_saga("saga-cap-a", account_id="acct-1")
        status = self.start_saga("saga-cap-b", account_id="acct-2")
        assert status == SagaStatus.QUEUED
        self.checked.configure_limits(2, 8)
        assert self.checked.saga_status(SagaId("saga-cap-b")) == SagaStatus.PENDING

    def test_configure_limits_admits_by_priority_then_submission(self) -> None:
        self.checked.configure_limits(1, 8)
        self.start_saga("saga-p-active", account_id="acct-1")
        self.start_saga("saga-p-low", account_id="acct-2", priority=0)
        self.start_saga("saga-p-high", account_id="acct-3", priority=5)
        self.start_saga("saga-p-z-mid", account_id="acct-4", priority=3)
        self.start_saga("saga-p-a-mid", account_id="acct-2", priority=3)
        self.checked.configure_limits(3, 8)
        assert self.checked.saga_status(SagaId("saga-p-high")) == SagaStatus.PENDING  # [slug:saga_coord_impl.configure_limits.admits]
        assert self.checked.saga_status(SagaId("saga-p-z-mid")) == SagaStatus.PENDING
        assert self.checked.saga_status(SagaId("saga-p-a-mid")) == SagaStatus.QUEUED
        assert self.checked.saga_status(SagaId("saga-p-low")) == SagaStatus.QUEUED

    def test_admission_bounds_serializable_exclusion(self) -> None:
        self.checked.configure_limits(4, 8)
        self.start_saga("saga-ser-a", isolation=IsolationLevel.SERIALIZABLE)
        status = self.start_saga("saga-ser-b", isolation=IsolationLevel.SERIALIZABLE)
        assert status == SagaStatus.QUEUED
        active = self.checked.active_saga_ids()
        assert set(active) == {SagaId("saga-ser-a")}  # [slug:saga_coord_impl.admission_bounds]

    def test_step_saga_dispatches_forward_wave(self) -> None:
        self.start_saga("saga-step")
        self.checked.step_saga(SagaId("saga-step"))
        events = self.journal.read_saga_events("saga-step")
        completed_events = {
            event.step_id
            for event in events
            if event.kind == JournalEventKind.STEP_COMPLETED
        }
        assert completed_events == {"hold", "reserve"}  # [slug:saga_coord_impl.step_saga.forward_dispatch]
        assert self.ledger_state.balances[("acct-1", "USD")] == 99990
        assert self.inventory_state.stock["sku-1"] == 998

    def test_step_saga_compensates_after_lease_expiry(self) -> None:
        self.checked.configure_limits(2, 8)
        self.start_saga("saga-comp")
        self.checked.step_saga(SagaId("saga-comp"))
        expired = self.checked.advance_tick(5)
        assert SagaId("saga-comp") in expired
        assert self.checked.saga_status(SagaId("saga-comp")) == SagaStatus.COMPENSATING
        first = self.checked.step_saga(SagaId("saga-comp"))
        assert first == SagaStatus.COMPENSATING  # [slug:saga_coord_impl.step_saga.pivot_and_compensation]
        final = self.checked.step_saga(SagaId("saga-comp"))
        assert final == SagaStatus.COMPENSATED
        compensated = self.checked.compensated_steps(SagaId("saga-comp"))
        assert StepId("hold") in compensated
        assert StepId("reserve") in compensated
        events = self.journal.read_saga_events("saga-comp")
        compensated_events = {
            event.step_id
            for event in events
            if event.kind == JournalEventKind.STEP_COMPENSATED
        }
        assert compensated_events == {"hold", "reserve"}

    def test_step_saga_applies_step_overrides(self) -> None:
        payload = SagaPayload(
            account_id="acct-1",
            currency="USD",
            amount=10,
            sku="sku-1",
            quantity=2,
            ttl_ticks=5,
            step_overrides=(
                StepResourceOverride(
                    step_id=StepId("hold"),
                    account_id="acct-2",
                    currency="USD",
                    amount=25,
                    sku="sku-1",
                    quantity=2,
                ),
                StepResourceOverride(
                    step_id=StepId("reserve"),
                    account_id="acct-1",
                    currency="USD",
                    amount=10,
                    sku="sku-2",
                    quantity=7,
                ),
            ),
        )
        self.start_saga("saga-override", payload=payload)
        self.checked.step_saga(SagaId("saga-override"))
        assert self.ledger_state.balances[("acct-2", "USD")] == 99975
        assert self.ledger_state.balances[("acct-1", "USD")] == 100000
        assert self.inventory_state.stock["sku-2"] == 993
        assert self.inventory_state.stock["sku-1"] == 1000

    def test_step_saga_retries_post_pivot_retriable_step(self) -> None:
        self.checked.register_saga_plan(post_pivot_plan(PlanId("plan-retry")))
        before_ids = set(self.inventory_state.leases)
        self.start_saga("saga-retry", plan_id=PlanId("plan-retry"))
        self.checked.step_saga(SagaId("saga-retry"))
        created = set(self.inventory_state.leases) - before_ids
        assert len(created) == 1
        lease = self.inventory_state.leases[next(iter(created))]
        self.checked.step_saga(SagaId("saga-retry"))
        inventory = MagicMock(wraps=self.inventory)
        inventory.extend_lease.side_effect = [LockTimeoutException(), lease]
        self.register_mock(inventory, key=InventoryLock)
        status = self.checked.step_saga(SagaId("saga-retry"))
        assert status == SagaStatus.COMPLETED
        assert inventory.extend_lease.call_count == 2

    def test_run_to_completion_seals_terminal(self) -> None:
        self.start_saga("saga-run")
        status = self.checked.run_to_completion(SagaId("saga-run"))
        assert status == SagaStatus.COMPLETED
        assert "saga-run" in self.journal_state.terminal  # [slug:saga_coord_impl.run_to_completion.seal_terminal]

    def test_run_to_completion_persistence_failure_raises(self) -> None:
        self.start_saga("saga-run-io")
        journal = MagicMock(wraps=self.journal)
        journal.mark_terminal.side_effect = JournalIOException()
        self.register_mock(journal, key=AuditJournal)
        self.checked.violating(CoordinatorIOException).run_to_completion(SagaId("saga-run-io"))

    def test_recover_saga_persistence_failure_raises(self) -> None:
        self.start_saga("saga-recover-io")
        self.inject_journal_unwritable()
        self.checked.violating(CoordinatorIOException).recover_saga(SagaId("saga-recover-io"))

    def test_abort_saga_records_abort_marker(self) -> None:
        self.start_saga("saga-abort")
        status = self.checked.abort_saga(SagaId("saga-abort"))
        assert status in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)
        events = self.journal.read_saga_events("saga-abort")
        assert any(event.kind == JournalEventKind.STEP_FAILED for event in events)  # [slug:saga_coord_impl.abort_saga.journal_abort]

    def test_requeue_failed_saga_reopens_compensation(self) -> None:
        self.start_saga("saga-requeue")
        self.checked.step_saga(SagaId("saga-requeue"))
        self.journal.append_event(
            "saga-requeue",
            EventId("saga-requeue-failed"),
            JournalEventKind.STEP_FAILED,
            "hold",
            "injected failure",
        )
        failed = self.checked.recover_saga(SagaId("saga-requeue"))
        assert failed == SagaStatus.FAILED
        journal = MagicMock(wraps=self.journal)
        self.register_mock(journal, key=AuditJournal)
        status = self.checked.requeue_failed_saga(SagaId("saga-requeue"), 1)
        assert status == SagaStatus.COMPENSATING  # [slug:saga_coord_impl.requeue_failed_saga.epoch_reopen]
        follow = self.checked.step_saga(SagaId("saga-requeue"))
        assert follow == SagaStatus.COMPENSATING
        assert any(
            call.args[2] == JournalEventKind.STEP_COMPENSATED
            for call in journal.append_event.call_args_list
        )

    def test_advance_tick_expires_lease_and_cascades(self) -> None:
        self.checked.configure_limits(1, 8)
        self.start_saga("saga-lease")
        self.checked.step_saga(SagaId("saga-lease"))
        self.start_saga("saga-dependent", depends_on=(SagaId("saga-lease"),))
        self.start_saga("saga-waiting", account_id="acct-2")
        assert tuple(self.checked.advance_tick(4)) == ()
        assert self.checked.saga_status(SagaId("saga-lease")) == SagaStatus.RUNNING
        expired = self.checked.advance_tick(1)
        assert SagaId("saga-lease") in expired  # [slug:saga_coord_impl.advance_tick.expire_and_cascade]
        assert self.checked.saga_status(SagaId("saga-lease")) == SagaStatus.COMPENSATING
        assert self.checked.saga_status(SagaId("saga-dependent")) in (
            SagaStatus.COMPENSATED,
            SagaStatus.FAILED,
        )
        assert self.checked.saga_status(SagaId("saga-waiting")) == SagaStatus.QUEUED
        first = self.checked.step_saga(SagaId("saga-lease"))
        assert first == SagaStatus.COMPENSATING
        final = self.checked.step_saga(SagaId("saga-lease"))
        assert final == SagaStatus.COMPENSATED
        assert self.checked.saga_status(SagaId("saga-waiting")) == SagaStatus.PENDING

    def test_recover_saga_seals_unsealed_step_failure(self) -> None:
        self.start_saga("saga-recover")
        self.checked.step_saga(SagaId("saga-recover"))
        self.journal.append_event(
            "saga-recover",
            EventId("saga-recover-failed"),
            JournalEventKind.STEP_FAILED,
            "hold",
            "injected failure",
        )
        status = self.checked.recover_saga(SagaId("saga-recover"))
        assert status == SagaStatus.FAILED  # [slug:saga_coord_impl.recover_saga.reconcile_and_extend]
        assert "saga-recover" in self.journal_state.terminal

    def test_recover_saga_extends_active_lease(self) -> None:
        before_ids = set(self.inventory_state.leases)
        self.start_saga("saga-recover-lease")
        self.checked.step_saga(SagaId("saga-recover-lease"))
        created = set(self.inventory_state.leases) - before_ids
        assert len(created) == 1
        lease_id = next(iter(created))
        lease = self.inventory_state.leases[lease_id]
        assert lease.status == LeaseStatus.RESERVED
        before_ttl = lease.ttl_ticks
        self.checked.recover_saga(SagaId("saga-recover-lease"))
        after_ttl = self.inventory_state.leases[lease_id].ttl_ticks
        assert after_ttl > before_ttl

    def test_recover_saga_retries_lease_extension_on_timeout(self) -> None:
        before_ids = set(self.inventory_state.leases)
        self.start_saga("saga-recover-retry")
        self.checked.step_saga(SagaId("saga-recover-retry"))
        created = set(self.inventory_state.leases) - before_ids
        assert len(created) == 1
        lease = self.inventory_state.leases[next(iter(created))]
        inventory = MagicMock(wraps=self.inventory)
        inventory.extend_lease.side_effect = [LockTimeoutException(), lease]
        self.register_mock(inventory, key=InventoryLock)
        self.checked.recover_saga(SagaId("saga-recover-retry"))
        assert inventory.extend_lease.call_count == 2

    def test_submit_saga_batch_starts_items_and_journals(self) -> None:
        requests = (
            SagaBatchItem(
                saga_id=SagaId("saga-batch-a"),
                plan_id=PlanId("plan-1"),
                idempotency_key=IdempotencyKey("key-batch-a"),
                payload=seed_payload("acct-1"),
            ),
            SagaBatchItem(
                saga_id=SagaId("saga-batch-b"),
                plan_id=PlanId("plan-1"),
                idempotency_key=IdempotencyKey("key-batch-b"),
                payload=seed_payload("acct-2"),
            ),
        )
        statuses = self.checked.submit_saga_batch(requests)
        assert len(statuses) == 2
        started = {
            event.saga_id
            for event in (
                self.journal.read_saga_events("saga-batch-a")
                + self.journal.read_saga_events("saga-batch-b")
            )
            if event.kind == JournalEventKind.SAGA_STARTED
        }
        assert started == {"saga-batch-a", "saga-batch-b"}  # [slug:saga_coord_impl.submit_saga_batch.atomic_journal]

    def test_submit_saga_batch_persistence_failure_raises(self) -> None:
        self.inject_journal_unwritable()
        item = SagaBatchItem(
            saga_id=SagaId("saga-batch-io"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-io"),
            payload=seed_payload(),
        )
        self.checked.violating(CoordinatorIOException).submit_saga_batch([item])

    def test_submit_saga_batch_duplicate_saga_id_raises(self) -> None:
        first = SagaBatchItem(
            saga_id=SagaId("saga-batch-dup-id"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-dup-id-a"),
            payload=seed_payload(),
        )
        second = SagaBatchItem(
            saga_id=SagaId("saga-batch-dup-id"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-dup-id-b"),
            payload=seed_payload(),
        )
        self.checked.violating(InvalidBatchError).submit_saga_batch([first, second])

    def test_submit_saga_batch_dependency_cycle_raises(self) -> None:
        first = SagaBatchItem(
            saga_id=SagaId("saga-batch-cycle-a"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-cycle-a"),
            payload=seed_payload(),
            depends_on_sagas=(SagaId("saga-batch-cycle-b"),),
        )
        second = SagaBatchItem(
            saga_id=SagaId("saga-batch-cycle-b"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-cycle-b"),
            payload=seed_payload(),
            depends_on_sagas=(SagaId("saga-batch-cycle-a"),),
        )
        self.checked.violating(InvalidSagaDependencyError).submit_saga_batch([first, second])

    def test_submit_saga_batch_invalid_payload_raises(self) -> None:
        item = SagaBatchItem(
            saga_id=SagaId("saga-batch-payload"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-payload"),
            payload=seed_payload(amount=0),
        )
        self.checked.violating(InvalidPayloadError).submit_saga_batch([item])

    def test_submit_saga_batch_conflict_raises(self) -> None:
        self.start_saga("saga-batch-existing")
        item = SagaBatchItem(
            saga_id=SagaId("saga-batch-existing"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-existing-other"),
            payload=seed_payload(),
        )
        self.checked.violating(DuplicateSagaError).submit_saga_batch([item])

    def test_submit_saga_batch_duplicate_key_raises(self) -> None:
        first = SagaBatchItem(
            saga_id=SagaId("saga-batch-dup-a"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-dup"),
            payload=seed_payload(),
        )
        second = SagaBatchItem(
            saga_id=SagaId("saga-batch-dup-b"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-dup"),
            payload=seed_payload(),
        )
        self.checked.violating(InvalidBatchError).submit_saga_batch([first, second])

    def test_submit_saga_batch_invalid_deadline_raises(self) -> None:
        item = SagaBatchItem(
            saga_id=SagaId("saga-batch-deadline"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-deadline"),
            payload=seed_payload(),
            deadline_tick=0,
        )
        self.checked.violating(InvalidTickError).submit_saga_batch([item])

    def test_submit_saga_batch_quota_raises(self) -> None:
        self.checked.configure_limits(8, 1)
        first = SagaBatchItem(
            saga_id=SagaId("saga-batch-quota-a"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-quota-a"),
            payload=seed_payload(),
        )
        second = SagaBatchItem(
            saga_id=SagaId("saga-batch-quota-b"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch-quota-b"),
            payload=seed_payload(),
        )
        self.checked.violating(QuotaExceededError).submit_saga_batch([first, second])

    def test_register_duplicate_plan_raises(self) -> None:
        self.checked.violating(DuplicatePlanError).register_saga_plan(seed_plan())

    def test_register_empty_plan_raises(self) -> None:
        self.checked.violating(InvalidPlanError).register_saga_plan(
            SagaPlan(plan_id=PlanId("plan-empty"), steps=())
        )

    def test_start_unknown_plan_raises(self) -> None:
        self.checked.violating(UnknownPlanError).start_saga(
            SagaId("saga-unknown-plan"),
            PlanId("plan-missing"),
            IdempotencyKey("key-unknown-plan"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_invalid_payload_raises(self) -> None:
        self.checked.violating(InvalidPayloadError).start_saga(
            SagaId("saga-bad-payload"),
            PlanId("plan-1"),
            IdempotencyKey("key-bad-payload"),
            seed_payload(amount=0),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_duplicate_saga_raises(self) -> None:
        self.start_saga("saga-dup", idempotency_key="key-dup")
        self.checked.violating(DuplicateSagaError).start_saga(
            SagaId("saga-dup"),
            PlanId("plan-1"),
            IdempotencyKey("key-dup-other"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_idempotency_conflict_raises(self) -> None:
        self.start_saga("saga-conflict", idempotency_key="key-shared")
        self.checked.violating(IdempotencyConflictError).start_saga(
            SagaId("saga-conflict-other"),
            PlanId("plan-1"),
            IdempotencyKey("key-shared"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_invalid_dependency_raises(self) -> None:
        self.checked.violating(InvalidSagaDependencyError).start_saga(
            SagaId("saga-bad-dep"),
            PlanId("plan-1"),
            IdempotencyKey("key-bad-dep"),
            seed_payload(),
            0,
            (SagaId("saga-missing"),),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_invalid_deadline_raises(self) -> None:
        self.checked.violating(InvalidTickError).start_saga(
            SagaId("saga-bad-deadline"),
            PlanId("plan-1"),
            IdempotencyKey("key-bad-deadline"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            0,
        )

    def test_start_quota_exceeded_raises(self) -> None:
        self.checked.configure_limits(8, 1)
        self.start_saga("saga-quota-a")
        self.checked.violating(QuotaExceededError).start_saga(
            SagaId("saga-quota-b"),
            PlanId("plan-1"),
            IdempotencyKey("key-quota-b"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_start_journal_io_failure_raises(self) -> None:
        self.inject_journal_unwritable()
        self.checked.violating(CoordinatorIOException).start_saga(
            SagaId("saga-io"),
            PlanId("plan-1"),
            IdempotencyKey("key-io"),
            seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )

    def test_step_unknown_saga_raises(self) -> None:
        self.checked.violating(UnknownSagaError).step_saga(SagaId("saga-missing"))

    def test_step_queued_saga_raises(self) -> None:
        self.checked.configure_limits(1, 8)
        self.start_saga("saga-queued-a", account_id="acct-1")
        self.start_saga("saga-queued-b", account_id="acct-2")
        self.checked.violating(SagaQueuedError).step_saga(SagaId("saga-queued-b"))

    def test_step_terminal_saga_raises(self) -> None:
        self.start_saga("saga-terminal")
        self.checked.run_to_completion(SagaId("saga-terminal"))
        self.checked.violating(SagaTerminalError).step_saga(SagaId("saga-terminal"))

    def test_abort_terminal_saga_raises(self) -> None:
        self.start_saga("saga-abort-terminal")
        self.checked.run_to_completion(SagaId("saga-abort-terminal"))
        self.checked.violating(SagaTerminalError).abort_saga(SagaId("saga-abort-terminal"))

    def test_requeue_invalid_retries_raises(self) -> None:
        self.checked.violating(InvalidPayloadError).requeue_failed_saga(SagaId("saga-missing"), 0)

    def test_requeue_non_failed_saga_raises(self) -> None:
        self.start_saga("saga-not-failed")
        self.checked.violating(InvalidSagaStateError).requeue_failed_saga(
            SagaId("saga-not-failed"), 1
        )

    def test_advance_tick_invalid_raises(self) -> None:
        self.checked.violating(InvalidTickError).advance_tick(0)

    def test_submit_empty_batch_raises(self) -> None:
        self.checked.violating(InvalidBatchError).submit_saga_batch([])

    def test_submit_batch_unknown_plan_raises(self) -> None:
        item = SagaBatchItem(
            saga_id=SagaId("saga-batch-missing-plan"),
            plan_id=PlanId("plan-missing"),
            idempotency_key=IdempotencyKey("key-batch-missing-plan"),
            payload=seed_payload(),
        )
        self.checked.violating(UnknownPlanError).submit_saga_batch([item])

    def test_recover_unknown_saga_raises(self) -> None:
        self.checked.violating(UnknownSagaError).recover_saga(SagaId("saga-missing"))

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:47:58Z
# LAST_CHANGED: 2026-11-19T22:46:39Z
# CHANGES:
# - [2026-11-19T22:16:48Z] [kind:fix] [Lines: 5, 27, 567-568, 571-572, 652-667, 766-778, 806, 814] [Scope: TestSagaCoordinatorImplReal] Delta: Restore violating terminal for batch IO failure; add retry-evidence tests via counting inventory mock for post-pivot renewal and recover lease extension; add compensation success event test; misalign submission order vs saga id. | Why: Resolve speculative batch expectation and remaining retry/order coverage feedback.
# - [2026-11-19T22:20:19Z] [kind:fix] [Lines: 373-376, 672, 750] [Scope: SagaCoordinatorImplStateMachine,TestSagaCoordinatorImplReal] Delta: Replace fake @test_only calls: persistence hook reads journal fake state.writable via getattr; terminal assertions read journal_state.terminal set instead of FakeAuditJournal.is_terminal. | Why: Fix AttributeError against synthesized collaborator fakes lacking test_only queries.
# - [2026-11-19T22:25:21Z] [kind:fix] [Lines: 399, 433-444, 503-513, 807, 1005, del@504, del@652] [Scope: SagaCoordinatorImplStateMachine,TestSagaCoordinatorImplReal] Delta: Normalize SUT prefixed lock keys in inner_locked_resources so interface conflict oracle matches; inject collaborator faults via fresh disabled fakes re-registered and rebound instead of mutating availability state. | Why: Resolve lock-key mismatch and collab fault-injection feedback.
# - [2026-11-19T22:28:22Z] [kind:fix] [Lines: 606, 613, 726, 731, 734-735, del@504, del@605] [Scope: TestSagaCoordinatorImplReal] Delta: Re-enable ledger before capture-plan compensation so superseded release omission is asserted on a successful refund; advance_tick test now expects waiting saga QUEUED while expired saga compensates, PENDING only after terminal seal. | Why: Resolve compensation injection propagation and premature admission feedback.
# - [2026-11-19T22:31:37Z] [kind:fix] [Lines: 732-733, del@152, del@606, del@504, del@605] [Scope: TestSagaCoordinatorImplReal,capture_before_pivot_plan,requeue_plan] Delta: Avoid vault-unavailable gates in step_saga: capture omission plan now fails via inventory on a tail reserve, requeue uses an inventory-failure plan; compensation asserted across per-step calls in advance flow. | Why: Resolve disabled-fake propagation and single-call compensation granularity feedback.
# - [2026-11-19T22:34:24Z] [kind:fix] [Lines: 596-598, 600-604, 607-609, 611-612, 614-616, 694, 696-703, del@152, del@504, del@606, del@652] [Scope: TestSagaCoordinatorImplReal] Delta: Remove collaborator fault-gate step tests; drive compensation via lease-expiry auto-abort then per-step compensation, and create FAILED for requeue via recover sealing an injected STEP_FAILED. | Why: Avoid disabled-fake exception propagation under checked transitions.
# - [2026-11-19T22:39:02Z] [kind:fix] [Lines: 674-675, 679-685] [Scope: TestSagaCoordinatorImplReal] Delta: Add run_to_completion and recover_saga CoordinatorIOException translation witnesses; requeue epoch test now drives a follow-up step_saga and asserts a STEP_COMPENSATED event in the reopened stream. | Why: Close remaining pretense_coverage persistence and epoch witnesses.
# - [2026-11-19T22:42:21Z] [kind:fix] [Lines: superseded] [Scope: TestSagaCoordinatorImplReal] Delta: Requeue epoch test no longer reads the sealed base journal stream or drives a follow-up step on it; asserts only the reopened COMPENSATING/COMPENSATED status. | Why: Remove contradictory fresh-epoch base-stream event expectation.
# - [2026-11-19T22:44:05Z] [kind:fix] [Lines: 705-706, 708-714] [Scope: TestSagaCoordinatorImplReal] Delta: Requeue test uses a recording journal mock: expects COMPENSATING (no premature seal), drives a follow-up step_saga, and asserts a recorded STEP_COMPENSATED append for the fresh epoch. | Why: Satisfy fresh-epoch event recording witness without reading sealed base stream.
# - [2026-11-19T22:46:39Z] [kind:fix] [Lines: 22, 676-678] [Scope: TestSagaCoordinatorImplReal] Delta: run_to_completion IO witness uses a recording journal mock whose append_event succeeds while mark_terminal raises JournalIOException, exercising terminal-seal translation to CoordinatorIOException. | Why: Hit the mark_terminal persistence failure specifically.
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:47:58Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:47:35Z
# PRE_REQ_AUDIT: 2026-11-19T22:46:47Z
# --- END AUTOFAB METADATA ---


# === File: saga_coord_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Sequence, Tuple
import unittest

from pretense import (
    StateMachine,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case

from saga_coord_deepseek_flash_1.parts.saga_coord.lib.saga_coord import (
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

_TERMINAL_STATUSES = (SagaStatus.COMPLETED, SagaStatus.COMPENSATED, SagaStatus.FAILED)
_ACTIVE_STATUSES = (SagaStatus.PENDING, SagaStatus.RUNNING, SagaStatus.COMPENSATING)


def _step_pairing_valid(step: SagaStepDef, by_id: dict[StepId, SagaStepDef]) -> bool:
    target = by_id.get(step.target_step) if step.target_step is not None else None
    if step.action == StepKind.HOLD_FUNDS:
        return step.compensation == CompensationKind.RELEASE_HOLD and step.target_step is None
    if step.action == StepKind.CAPTURE_FUNDS:
        return (
            step.compensation == CompensationKind.REFUND_HOLD
            and target is not None
            and target.action == StepKind.HOLD_FUNDS
        )
    if step.action == StepKind.RESERVE_STOCK:
        return step.compensation == CompensationKind.RELEASE_STOCK and step.target_step is None
    if step.action == StepKind.RENEW_LEASE:
        return (
            step.compensation == CompensationKind.NONE
            and target is not None
            and target.action == StepKind.RESERVE_STOCK
        )
    if step.action == StepKind.COMMIT_STOCK:
        return (
            step.compensation == CompensationKind.NONE
            and target is not None
            and target.action == StepKind.RESERVE_STOCK
        )
    if step.action == StepKind.NOOP:
        return step.compensation == CompensationKind.NONE and step.target_step is None
    return False


def _plan_valid(plan: SagaPlan) -> bool:
    step_ids = [step.step_id for step in plan.steps]
    if len(step_ids) != len(set(step_ids)):
        return False
    known = set(step_ids)
    by_id = {step.step_id: step for step in plan.steps}
    deps_by_id: dict[StepId, set[StepId]] = {step.step_id: set(step.depends_on) for step in plan.steps}
    for step in plan.steps:
        for dep in step.depends_on:
            if dep not in known or dep == step.step_id:
                return False
    remaining: dict[StepId, set[StepId]] = {step_id: set(deps) for step_id, deps in deps_by_id.items()}
    resolved: set[StepId] = set()
    while remaining:
        ready = [step_id for step_id, deps in remaining.items() if deps <= resolved]
        if not ready:
            return False
        for step_id in ready:
            resolved.add(step_id)
            del remaining[step_id]
    ancestors: dict[StepId, set[StepId]] = {}
    for step_id in step_ids:
        seen: set[StepId] = set()
        stack = list(deps_by_id.get(step_id, ()))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(deps_by_id.get(current, ()))
        ancestors[step_id] = seen
    for step in plan.steps:
        if step.role == StepRole.PIVOT:
            for ancestor in ancestors[step.step_id]:
                if by_id[ancestor].role == StepRole.PIVOT:
                    return False
        if step.role in (StepRole.PIVOT, StepRole.RETRIABLE):
            if step.compensation != CompensationKind.NONE:
                return False
        if step.role == StepRole.COMPENSATABLE:
            if step.compensation == CompensationKind.NONE:
                return False
            for ancestor in ancestors[step.step_id]:
                ancestor_step = by_id[ancestor]
                if ancestor_step.role in (StepRole.PIVOT, StepRole.RETRIABLE):
                    return False
        if not _step_pairing_valid(step, by_id):
            return False
    return True


def _payload_valid(payload: SagaPayload) -> bool:
    if not payload.account_id or not payload.currency or not payload.sku:
        return False
    if payload.amount <= 0 or payload.quantity <= 0 or payload.ttl_ticks <= 0:
        return False
    seen: set[str] = set()
    for override in payload.step_overrides:
        if not override.step_id or not override.account_id:
            return False
        if not override.currency or not override.sku:
            return False
        if override.amount <= 0 or override.quantity <= 0:
            return False
        if override.step_id in seen:
            return False
        seen.add(override.step_id)
    return True


def _payload_resources(payload: SagaPayload) -> Tuple[str, ...]:
    return tuple(sorted({payload.account_id, payload.currency, payload.sku}))


def _deps_valid(sm: Any, saga_id: SagaId, deps: Sequence[SagaId]) -> bool:
    for dep in deps:
        if dep == saga_id:
            return False
        status = sm.inner_saga_status(dep)
        if status is None or status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
            return False
    return True


def _batch_valid(requests: Sequence[SagaBatchItem]) -> bool:
    if len(requests) == 0:
        return False
    saga_ids = [request.saga_id for request in requests]
    keys = [request.idempotency_key for request in requests]
    return len(saga_ids) == len(set(saga_ids)) and len(keys) == len(set(keys))


def _batch_plans_exist(sm: Any, requests: Sequence[SagaBatchItem]) -> bool:
    for request in requests:
        if not sm.inner_plan_exists(request.plan_id):
            return False
    return True


def _batch_payloads_valid(requests: Sequence[SagaBatchItem]) -> bool:
    for request in requests:
        if not _payload_valid(request.payload):
            return False
    return True


def _batch_saga_conflicts(sm: Any, requests: Sequence[SagaBatchItem]) -> bool:
    for request in requests:
        if sm.inner_saga_status(request.saga_id) is not None:
            return True
    return False


def _batch_deps_valid(sm: Any, requests: Sequence[SagaBatchItem]) -> bool:
    batch_ids = {request.saga_id for request in requests}
    for request in requests:
        for dep in request.depends_on_sagas:
            if dep == request.saga_id:
                return False
            if dep in batch_ids:
                continue
            status = sm.inner_saga_status(dep)
            if status is None or status in (SagaStatus.COMPENSATED, SagaStatus.FAILED):
                return False
    resolved = {dep for request in requests for dep in request.depends_on_sagas if dep not in batch_ids}
    remaining = {
        request.saga_id: {dep for dep in request.depends_on_sagas if dep in batch_ids}
        for request in requests
    }
    while remaining:
        ready = [saga_id for saga_id, deps in remaining.items() if deps <= resolved]
        if not ready:
            return False
        for saga_id in ready:
            resolved.add(saga_id)
            del remaining[saga_id]
    return True


def _batch_deadlines_valid(sm: Any, requests: Sequence[SagaBatchItem]) -> bool:
    tick = sm.inner_current_tick()
    for request in requests:
        if request.deadline_tick is not None and request.deadline_tick <= tick:
            return False
    return True


def _batch_quota_ok(sm: Any, requests: Sequence[SagaBatchItem]) -> bool:
    added: dict[str, int] = {}
    for request in requests:
        account_id = request.payload.account_id
        added[account_id] = added.get(account_id, 0) + 1
    limit = sm.inner_max_per_account_sagas()
    for account_id, count in added.items():
        if sm.inner_account_saga_count(account_id) + count > limit:
            return False
    return True


class SagaCoordinatorStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for SagaCoordinator."""

    @transition(SagaCoordinator.configure_limits)
    def configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        require_arg(max_active_sagas > 0, error=InvalidSagaStateError)  # [slug:saga_coord.configure_limits.invalid]
        require_arg(max_per_account_sagas > 0, error=InvalidSagaStateError)
        before_active = self.inner_active_saga_ids()
        before_queued = self.inner_queued_saga_ids()
        expected_admitted = self.inner_queued_admissible_ids(
            max_active_sagas,
            max_per_account_sagas,
        )
        self.inner_configure_limits(max_active_sagas, max_per_account_sagas)
        after_active = self.inner_active_saga_ids()
        after_queued = self.inner_queued_saga_ids()
        max_active_after = self.inner_max_active_sagas()
        max_per_account_after = self.inner_max_per_account_sagas()
        newly_active = tuple(saga_id for saga_id in after_active if saga_id not in before_active)
        assert max_active_after == max_active_sagas  # [slug:saga_coord.configure_limits.configured]
        assert max_per_account_after == max_per_account_sagas
        assert set(newly_active) == set(expected_admitted)
        assert len(newly_active) == len(expected_admitted)
        assert len(after_active) == len(before_active) + len(expected_admitted)
        assert len(after_queued) == len(before_queued) - len(expected_admitted)
        assert len(after_active) + len(after_queued) == len(before_active) + len(before_queued)
        assert after_active == tuple(sorted(after_active))

    @transition(SagaCoordinator.register_saga_plan)
    def register_saga_plan(self, plan: SagaPlan) -> None:
        require_arg(not self.inner_plan_exists(plan.plan_id), error=DuplicatePlanError)  # [slug:saga_coord.register_saga_plan.duplicate_plan]
        require_arg(
            len(plan.steps) > 0 and plan.max_compensation_retries >= 0,
            error=InvalidPlanError,
        )  # [slug:saga_coord.register_saga_plan.empty_or_negative_retries]
        require_arg(_plan_valid(plan), error=InvalidPlanError)  # [slug:saga_coord.register_saga_plan.invalid_dag_or_pairing]
        self.inner_register_saga_plan(plan)
        exists_after = self.inner_plan_exists(plan.plan_id)
        assert exists_after  # [slug:saga_coord.register_saga_plan.registered]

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
        require_arg(self.inner_plan_exists(plan_id), error=UnknownPlanError)  # [slug:saga_coord.start_saga.unknown_plan]
        require_arg(_payload_valid(payload), error=InvalidPayloadError)  # [slug:saga_coord.start_saga.invalid_payload]
        existing_key = self.inner_saga_idempotency_key(saga_id)
        require_arg(
            existing_key is None or existing_key == idempotency_key,
            error=DuplicateSagaError,
        )  # [slug:saga_coord.start_saga.duplicate_saga]
        require_arg(
            self.inner_idempotency_saga_id(idempotency_key) is None
            or (
                self.inner_idempotency_saga_id(idempotency_key) == saga_id
                and self.inner_saga_plan_id(saga_id) == plan_id
                and self.inner_saga_payload(saga_id) == payload
            ),
            error=IdempotencyConflictError,
        )  # [slug:saga_coord.start_saga.idempotency_conflict]
        require_arg(
            _deps_valid(self, saga_id, depends_on_sagas),
            error=InvalidSagaDependencyError,
        )  # [slug:saga_coord.start_saga.invalid_dependency]
        require_arg(
            deadline_tick is None or deadline_tick > self.inner_current_tick(),
            error=InvalidTickError,
        )  # [slug:saga_coord.start_saga.invalid_deadline]
        require_arg(
            self.inner_saga_status(saga_id) is not None
            or self.inner_account_saga_count(payload.account_id) < self.inner_max_per_account_sagas(),
            error=QuotaExceededError,
        )  # [slug:saga_coord.start_saga.quota_exceeded]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.start_saga.io_error]
        status_before = self.inner_saga_status(saga_id)
        active_before = self.inner_active_saga_ids()
        queued_before = self.inner_queued_saga_ids()
        locks_before = self.inner_locked_resources()
        resources = _payload_resources(payload) if isolation == IsolationLevel.SERIALIZABLE else ()
        conflict_before = bool(set(resources) & set(locks_before))
        max_active_before = self.inner_max_active_sagas()
        max_per_account_before = self.inner_max_per_account_sagas()
        deps_completed = all(
            self.inner_saga_status(dep) == SagaStatus.COMPLETED for dep in depends_on_sagas
        )
        capacity_ok = len(active_before) < max_active_before
        account_ok = self.inner_account_saga_count(payload.account_id) < max_per_account_before
        admissible = capacity_ok and account_ok and deps_completed and not conflict_before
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
        status_after = self.inner_saga_status(saga_id)
        active_after = self.inner_active_saga_ids()
        locks_after = self.inner_locked_resources()
        assert status_after is not None
        assert ret == status_after
        assert locks_after == tuple(sorted(locks_after))
        if status_before is not None:
            assert status_after == status_before  # [slug:saga_coord.start_saga.idempotent]
            assert len(active_after) == len(active_before)
        else:
            assert status_after in (SagaStatus.PENDING, SagaStatus.QUEUED)  # [slug:saga_coord.start_saga.started]
            if admissible:
                assert status_after == SagaStatus.PENDING
            else:
                assert status_after == SagaStatus.QUEUED
        with whenRaised(CoordinatorIOException):
            assert self.inner_saga_status(saga_id) == status_before
            assert self.inner_active_saga_ids() == active_before
            assert self.inner_queued_saga_ids() == queued_before
            assert self.inner_locked_resources() == locks_before
        return ret

    @transition(SagaCoordinator.step_saga)
    def step_saga(self, saga_id: SagaId) -> SagaStatus:
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.step_saga.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) != SagaStatus.QUEUED, error=SagaQueuedError)  # [slug:saga_coord.step_saga.queued]
        require_arg(
            self.inner_saga_status(saga_id) not in _TERMINAL_STATUSES,
            error=SagaTerminalError,
        )  # [slug:saga_coord.step_saga.terminal]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.step_saga.io_error]
        status_before = self.inner_saga_status(saga_id)
        completed_before = self.inner_completed_steps(saga_id)
        compensated_before = self.inner_compensated_steps(saga_id)
        ret = self.inner_step_saga(saga_id)
        status_after = self.inner_saga_status(saga_id)
        completed_after = self.inner_completed_steps(saga_id)
        compensated_after = self.inner_compensated_steps(saga_id)
        progressed = (
            len(completed_after) > len(completed_before)
            or len(compensated_after) > len(compensated_before)
            or (
                status_after != status_before
                and status_after
                in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED, SagaStatus.FAILED)
            )
        )
        assert ret == status_after
        assert status_after in (
            SagaStatus.RUNNING,
            SagaStatus.COMPLETED,
            SagaStatus.COMPENSATING,
            SagaStatus.COMPENSATED,
            SagaStatus.FAILED,
        )
        assert progressed  # [slug:saga_coord.step_saga.stepped]
        assert len(completed_after) == len(set(completed_after))
        assert len(compensated_after) == len(set(compensated_after))
        return ret

    @transition(SagaCoordinator.run_to_completion)
    def run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.run_to_completion.unknown_saga]
        require_arg(self.inner_saga_status(saga_id) != SagaStatus.QUEUED, error=SagaQueuedError)  # [slug:saga_coord.run_to_completion.queued]
        require_arg(
            self.inner_saga_status(saga_id) not in _TERMINAL_STATUSES,
            error=SagaTerminalError,
        )  # [slug:saga_coord.run_to_completion.terminal]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.run_to_completion.io_error]
        ret = self.inner_run_to_completion(saga_id)
        status_after = self.inner_saga_status(saga_id)
        assert ret == status_after
        assert status_after in _TERMINAL_STATUSES  # [slug:saga_coord.run_to_completion.completed]
        return ret

    @transition(SagaCoordinator.abort_saga)
    def abort_saga(self, saga_id: SagaId) -> SagaStatus:
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.abort_saga.unknown_saga]
        require_arg(
            self.inner_saga_status(saga_id) not in _TERMINAL_STATUSES,
            error=SagaTerminalError,
        )  # [slug:saga_coord.abort_saga.terminal]
        require_arg(not self.inner_pivot_completed(saga_id), error=PivotReachedError)  # [slug:saga_coord.abort_saga.pivot_reached]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.abort_saga.io_error]
        status_before = self.inner_saga_status(saga_id)
        ret = self.inner_abort_saga(saga_id)
        status_after = self.inner_saga_status(saga_id)
        assert ret == status_after
        assert status_after != status_before
        assert status_after in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)  # [slug:saga_coord.abort_saga.aborted]
        return ret

    @transition(SagaCoordinator.requeue_failed_saga)
    def requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        require_arg(extra_retries > 0, error=InvalidPayloadError)  # [slug:saga_coord.requeue_failed_saga.invalid_retries]
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.requeue_failed_saga.unknown_saga]
        require_arg(
            self.inner_saga_status(saga_id) == SagaStatus.FAILED,
            error=InvalidSagaStateError,
        )  # [slug:saga_coord.requeue_failed_saga.invalid_state]
        require_arg(not self.inner_pivot_completed(saga_id), error=PivotReachedError)  # [slug:saga_coord.requeue_failed_saga.pivot_reached]
        status_before = self.inner_saga_status(saga_id)
        ret = self.inner_requeue_failed_saga(saga_id, extra_retries)
        status_after = self.inner_saga_status(saga_id)
        assert ret == status_after
        assert status_after != status_before
        assert status_after in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED)  # [slug:saga_coord.requeue_failed_saga.requeued]
        return ret

    @transition(SagaCoordinator.advance_tick)
    def advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        require_arg(ticks > 0, error=InvalidTickError)  # [slug:saga_coord.advance_tick.invalid_ticks]
        tick_before = self.inner_current_tick()
        active_before = self.inner_active_saga_ids()
        queued_before = self.inner_queued_saga_ids()
        candidates = tuple(sorted(set(active_before) | set(queued_before)))
        deadlines = {saga_id: self.inner_saga_deadline(saga_id) for saga_id in candidates}
        lease_ttls = {saga_id: self.inner_saga_lease_ttl(saga_id) for saga_id in candidates}
        ret = self.inner_advance_tick(ticks)
        tick_after = self.inner_current_tick()
        expected_ids: list[SagaId] = []
        for saga_id in candidates:
            deadline = deadlines[saga_id]
            lease_ttl = lease_ttls[saga_id]
            if deadline is not None and deadline <= tick_after:
                expected_ids.append(saga_id)
            elif lease_ttl is not None and lease_ttl - ticks <= 0:
                expected_ids.append(saga_id)
        expected_expired = tuple(sorted(expected_ids))
        expired_statuses = tuple(self.inner_saga_status(saga_id) for saga_id in ret)
        sealed = all(
            status in (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED, SagaStatus.FAILED)
            for status in expired_statuses
        )
        assert tick_after == tick_before + ticks  # [slug:saga_coord.advance_tick.advanced]
        assert tuple(ret) == expected_expired
        assert sealed
        assert tuple(ret) == tuple(sorted(ret))
        return ret

    @transition(SagaCoordinator.recover_saga)
    def recover_saga(self, saga_id: SagaId) -> SagaStatus:
        require_arg(self.inner_saga_status(saga_id) is not None, error=UnknownSagaError)  # [slug:saga_coord.recover_saga.unknown_saga]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.recover_saga.io_error]
        ret = self.inner_recover_saga(saga_id)
        status_after = self.inner_saga_status(saga_id)
        assert ret == status_after  # [slug:saga_coord.recover_saga.recovered]
        assert status_after is not None
        return ret

    @transition(SagaCoordinator.submit_saga_batch)
    def submit_saga_batch(self, requests: Sequence[SagaBatchItem]) -> Tuple[SagaStatus, ...]:
        require_arg(_batch_valid(requests), error=InvalidBatchError)  # [slug:saga_coord.submit_saga_batch.invalid_batch]
        require_arg(
            _batch_plans_exist(self, requests),
            error=UnknownPlanError,
        )  # [slug:saga_coord.submit_saga_batch.unknown_plan]
        require_arg(
            _batch_payloads_valid(requests),
            error=InvalidPayloadError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_payload]
        require_arg(
            not _batch_saga_conflicts(self, requests),
            error=DuplicateSagaError,
        )  # [slug:saga_coord.submit_saga_batch.conflict]
        key_owners = tuple(
            self.inner_idempotency_saga_id(request.idempotency_key) for request in requests
        )
        require_arg(
            all(owner is None for owner in key_owners),
            error=IdempotencyConflictError,
        )  # [slug:saga_coord.submit_saga_batch.conflict]
        require_arg(
            _batch_deps_valid(self, requests),
            error=InvalidSagaDependencyError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_dependency]
        require_arg(
            _batch_deadlines_valid(self, requests),
            error=InvalidTickError,
        )  # [slug:saga_coord.submit_saga_batch.invalid_deadline]
        require_arg(_batch_quota_ok(self, requests), error=QuotaExceededError)  # [slug:saga_coord.submit_saga_batch.quota_exceeded]
        require_env(self.inner_is_persistent(), CoordinatorIOException)  # [slug:saga_coord.submit_saga_batch.io_error]
        active_before = self.inner_active_saga_ids()
        queued_before = self.inner_queued_saga_ids()
        locks_before = self.inner_locked_resources()
        statuses_before = tuple(self.inner_saga_status(request.saga_id) for request in requests)
        ret = self.inner_submit_saga_batch(requests)
        statuses_after = tuple(self.inner_saga_status(request.saga_id) for request in requests)
        active_after = self.inner_active_saga_ids()
        assert len(ret) == len(requests)  # [slug:saga_coord.submit_saga_batch.submitted]
        assert tuple(ret) == statuses_after
        assert all(status is not None for status in statuses_after)
        assert len(active_after) >= len(active_before)
        with whenRaised(CoordinatorIOException):
            assert tuple(self.inner_saga_status(request.saga_id) for request in requests) == statuses_before
            assert self.inner_active_saga_ids() == active_before
            assert self.inner_queued_saga_ids() == queued_before
            assert self.inner_locked_resources() == locks_before
        return ret

    def inner_configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None: ...

    def inner_register_saga_plan(self, plan: SagaPlan) -> None: ...

    def inner_start_saga(
        self,
        saga_id: SagaId,
        plan_id: PlanId,
        idempotency_key: IdempotencyKey,
        payload: SagaPayload,
        priority: int,
        depends_on_sagas: Tuple[SagaId, ...],
        isolation: IsolationLevel,
        deadline_tick: Optional[int],
    ) -> SagaStatus: ...

    def inner_step_saga(self, saga_id: SagaId) -> SagaStatus: ...

    def inner_run_to_completion(self, saga_id: SagaId) -> SagaStatus: ...

    def inner_abort_saga(self, saga_id: SagaId) -> SagaStatus: ...

    def inner_requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus: ...

    def inner_advance_tick(self, ticks: int) -> Tuple[SagaId, ...]: ...

    def inner_recover_saga(self, saga_id: SagaId) -> SagaStatus: ...

    def inner_submit_saga_batch(self, requests: Sequence[SagaBatchItem]) -> Tuple[SagaStatus, ...]: ...

    def inner_saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]: ...

    def inner_saga_idempotency_key(self, saga_id: SagaId) -> Optional[IdempotencyKey]: ...

    def inner_idempotency_saga_id(self, idempotency_key: IdempotencyKey) -> Optional[SagaId]: ...

    def inner_saga_plan_id(self, saga_id: SagaId) -> Optional[PlanId]: ...

    def inner_saga_payload(self, saga_id: SagaId) -> Optional[SagaPayload]: ...

    def inner_saga_deadline(self, saga_id: SagaId) -> Optional[int]: ...

    def inner_saga_lease_ttl(self, saga_id: SagaId) -> Optional[int]: ...

    def inner_account_saga_count(self, account_id: str) -> int: ...

    def inner_max_active_sagas(self) -> int: ...

    def inner_max_per_account_sagas(self) -> int: ...

    def inner_pivot_completed(self, saga_id: SagaId) -> bool: ...

    def inner_is_persistent(self) -> bool: ...

    def inner_completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]: ...

    def inner_compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]: ...

    def inner_active_saga_ids(self) -> Tuple[SagaId, ...]: ...

    def inner_queued_saga_ids(self) -> Tuple[SagaId, ...]: ...

    def inner_queued_admissible_ids(self, max_active_sagas: int, max_per_account_sagas: int) -> Tuple[SagaId, ...]: ...

    def inner_plan_exists(self, plan_id: PlanId) -> bool: ...

    def inner_current_tick(self) -> int: ...

    def inner_locked_resources(self) -> Tuple[str, ...]: ...


@dataclass
class SagaRecordState:
    """Internal model record owned by SagaCoordinatorFakeStateMachine."""

    status: SagaStatus
    plan_id: str
    idempotency_key: str
    payload: SagaPayload
    priority: int = 0
    depends_on: Tuple[str, ...] = ()
    isolation: IsolationLevel = IsolationLevel.READ_COMMITTED
    deadline_tick: Optional[int] = None
    lease_ttl: Optional[int] = None
    completed: list[str] = field(default_factory=list)
    compensated: list[str] = field(default_factory=list)
    pivot_completed: bool = False
    locks: Tuple[str, ...] = ()


@dataclass
class SagaCoordinatorState:
    """Model state owned exclusively by SagaCoordinatorFakeStateMachine."""

    plans: dict[str, SagaPlan] = field(default_factory=dict)
    sagas: dict[str, SagaRecordState] = field(default_factory=dict)
    current_tick: int = 0
    max_active_sagas: int = 8
    max_per_account_sagas: int = 8
    persistent: bool = True


def _seed_plan() -> SagaPlan:
    return SagaPlan(
        plan_id=PlanId("plan-1"),
        steps=(
            SagaStepDef(
                step_id=StepId("reserve"),
                depends_on=(),
                action=StepKind.RESERVE_STOCK,
                compensation=CompensationKind.RELEASE_STOCK,
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("hold"),
                depends_on=(),
                action=StepKind.HOLD_FUNDS,
                compensation=CompensationKind.RELEASE_HOLD,
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("capture"),
                depends_on=(StepId("hold"),),
                action=StepKind.CAPTURE_FUNDS,
                compensation=CompensationKind.REFUND_HOLD,
                target_step=StepId("hold"),
                role=StepRole.COMPENSATABLE,
            ),
            SagaStepDef(
                step_id=StepId("commit"),
                depends_on=(StepId("reserve"),),
                action=StepKind.COMMIT_STOCK,
                compensation=CompensationKind.NONE,
                target_step=StepId("reserve"),
                role=StepRole.PIVOT,
            ),
        ),
        max_compensation_retries=1,
    )


def _seed_payload() -> SagaPayload:
    return SagaPayload(
        account_id="acct-1",
        currency="USD",
        amount=10,
        sku="sku-1",
        quantity=2,
        ttl_ticks=5,
    )


def _alternate_plan() -> SagaPlan:
    plan = _seed_plan()
    return SagaPlan(
        plan_id=PlanId("plan-2"),
        steps=plan.steps,
        max_compensation_retries=plan.max_compensation_retries,
    )


class SagaCoordinatorFakeStateMachine(SagaCoordinatorStateMachine):
    """Stateful in-memory fake for SagaCoordinator."""

    def __init__(
        self,
        state: Optional[SagaCoordinatorState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state, singletons=singletons)

    def make_initial_state(self) -> SagaCoordinatorState:
        plan = _seed_plan()
        payload = _seed_payload()
        return SagaCoordinatorState(
            plans={plan.plan_id: plan},
            sagas={
                "saga-seed": SagaRecordState(
                    status=SagaStatus.PENDING,
                    plan_id="plan-1",
                    idempotency_key="key-seed",
                    payload=payload,
                    lease_ttl=10,
                ),
                "saga-queued": SagaRecordState(
                    status=SagaStatus.QUEUED,
                    plan_id="plan-1",
                    idempotency_key="key-queued",
                    payload=payload,
                ),
            },
        )

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state = self.make_initial_state()

    def _active_records(self) -> list[tuple[str, SagaRecordState]]:
        return [
            (saga_id, record)
            for saga_id, record in sorted(self.state.sagas.items())
            if record.status in _ACTIVE_STATUSES
        ]

    def _account_count(self, account_id: str) -> int:
        count = 0
        for record in self.state.sagas.values():
            if record.status in _ACTIVE_STATUSES and record.payload.account_id == account_id:
                count += 1
        return count

    def _deps_completed(self, record: SagaRecordState) -> bool:
        for dep in record.depends_on:
            dep_record = self.state.sagas.get(dep)
            if dep_record is None or dep_record.status != SagaStatus.COMPLETED:
                return False
        return True

    def _release_locks(self, record: SagaRecordState) -> None:
        record.locks = ()

    def _admit(self) -> None:
        while len(self._active_records()) < self.state.max_active_sagas:
            ordered = [
                (-record.priority, saga_id, record)
                for saga_id, record in sorted(self.state.sagas.items())
                if record.status == SagaStatus.QUEUED
            ]
            ordered.sort()
            admitted = False
            for _, _, record in ordered:
                if self._account_count(record.payload.account_id) >= self.state.max_per_account_sagas:
                    continue
                if not self._deps_completed(record):
                    continue
                if record.isolation == IsolationLevel.SERIALIZABLE:
                    resources = _payload_resources(record.payload)
                    if set(resources) & set(self.inner_locked_resources()):
                        continue
                record.status = SagaStatus.PENDING
                if record.isolation == IsolationLevel.SERIALIZABLE:
                    record.locks = _payload_resources(record.payload)
                admitted = True
                break
            if not admitted:
                break

    def inner_configure_limits(self, max_active_sagas: int, max_per_account_sagas: int) -> None:
        self.state.max_active_sagas = max_active_sagas
        self.state.max_per_account_sagas = max_per_account_sagas
        self._admit()

    def inner_register_saga_plan(self, plan: SagaPlan) -> None:
        self.state.plans[plan.plan_id] = plan

    def inner_start_saga(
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
        existing = self.state.sagas.get(saga_id)
        if existing is not None:
            return existing.status
        record = SagaRecordState(
            status=SagaStatus.QUEUED,
            plan_id=plan_id,
            idempotency_key=idempotency_key,
            payload=payload,
            priority=priority,
            depends_on=tuple(depends_on_sagas),
            isolation=isolation,
            deadline_tick=deadline_tick,
        )
        capacity_ok = len(self._active_records()) < self.state.max_active_sagas
        account_ok = self._account_count(payload.account_id) < self.state.max_per_account_sagas
        resources = _payload_resources(payload) if isolation == IsolationLevel.SERIALIZABLE else ()
        lock_ok = not (set(resources) & set(self.inner_locked_resources()))
        if capacity_ok and account_ok and lock_ok and self._deps_completed(record):
            record.status = SagaStatus.PENDING
            if isolation == IsolationLevel.SERIALIZABLE:
                record.locks = tuple(resources)
        self.state.sagas[saga_id] = record
        return record.status

    def _advance_forward(self, record: SagaRecordState) -> None:
        plan = self.state.plans[record.plan_id]
        completed = set(record.completed)
        ready = [
            step
            for step in plan.steps
            if step.step_id not in completed and all(dep in completed for dep in step.depends_on)
        ]
        for step_id, step in sorted((step.step_id, step) for step in ready):
            completed.add(step_id)
            record.completed.append(step_id)
            if step.role == StepRole.PIVOT:
                record.pivot_completed = True
        if set(step.step_id for step in plan.steps) <= completed:
            record.status = SagaStatus.COMPLETED
            self._release_locks(record)
            self._admit()
        else:
            record.status = SagaStatus.RUNNING

    def inner_step_saga(self, saga_id: SagaId) -> SagaStatus:
        record = self.state.sagas[saga_id]
        self._advance_forward(record)
        return record.status

    def inner_run_to_completion(self, saga_id: SagaId) -> SagaStatus:
        record = self.state.sagas[saga_id]
        plan = self.state.plans[record.plan_id]
        completed = set(record.completed)
        for step in plan.steps:
            if step.step_id not in completed:
                completed.add(step.step_id)
                record.completed.append(step.step_id)
            if step.role == StepRole.PIVOT:
                record.pivot_completed = True
        record.status = SagaStatus.COMPLETED
        self._release_locks(record)
        self._admit()
        return record.status

    def _remaining_compensations(self, record: SagaRecordState) -> list[str]:
        plan = self.state.plans[record.plan_id]
        compensated = set(record.compensated)
        return [
            step.step_id
            for step in plan.steps
            if step.step_id in record.completed
            and step.step_id not in compensated
            and step.compensation != CompensationKind.NONE
        ]

    def inner_abort_saga(self, saga_id: SagaId) -> SagaStatus:
        record = self.state.sagas[saga_id]
        if record.status == SagaStatus.QUEUED:
            record.status = SagaStatus.COMPENSATED
        elif self._remaining_compensations(record):
            record.status = SagaStatus.COMPENSATING
        else:
            record.status = SagaStatus.COMPENSATED
        if record.status == SagaStatus.COMPENSATED:
            self._release_locks(record)
            self._admit()
        return record.status

    def inner_requeue_failed_saga(self, saga_id: SagaId, extra_retries: int) -> SagaStatus:
        record = self.state.sagas[saga_id]
        if self._remaining_compensations(record):
            record.status = SagaStatus.COMPENSATING
        else:
            record.status = SagaStatus.COMPENSATED
            self._release_locks(record)
            self._admit()
        return record.status

    def inner_advance_tick(self, ticks: int) -> Tuple[SagaId, ...]:
        self.state.current_tick += ticks
        expired: list[SagaId] = []
        for saga_id, record in sorted(self.state.sagas.items()):
            if record.status in _TERMINAL_STATUSES:
                continue
            expired_by_deadline = (
                record.deadline_tick is not None
                and record.deadline_tick <= self.state.current_tick
            )
            expired_by_lease = False
            if record.lease_ttl is not None:
                record.lease_ttl -= ticks
                expired_by_lease = record.lease_ttl <= 0
            if expired_by_deadline or expired_by_lease:
                record.lease_ttl = None
                if record.pivot_completed:
                    record.status = SagaStatus.FAILED
                else:
                    record.status = SagaStatus.COMPENSATED
                self._release_locks(record)
                expired.append(SagaId(saga_id))
        self._admit()
        return tuple(sorted(expired))

    def inner_recover_saga(self, saga_id: SagaId) -> SagaStatus:
        return self.state.sagas[saga_id].status

    def inner_submit_saga_batch(self, requests: Sequence[SagaBatchItem]) -> Tuple[SagaStatus, ...]:
        statuses: list[SagaStatus] = []
        for request in requests:
            statuses.append(
                self.inner_start_saga(
                    request.saga_id,
                    request.plan_id,
                    request.idempotency_key,
                    request.payload,
                    request.priority,
                    request.depends_on_sagas,
                    request.isolation,
                    request.deadline_tick,
                )
            )
        return tuple(statuses)

    def inner_saga_status(self, saga_id: SagaId) -> Optional[SagaStatus]:
        record = self.state.sagas.get(saga_id)
        return record.status if record is not None else None

    def inner_saga_idempotency_key(self, saga_id: SagaId) -> Optional[IdempotencyKey]:
        record = self.state.sagas.get(saga_id)
        return IdempotencyKey(record.idempotency_key) if record is not None else None

    def inner_idempotency_saga_id(self, idempotency_key: IdempotencyKey) -> Optional[SagaId]:
        for saga_id, record in sorted(self.state.sagas.items()):
            if record.idempotency_key == idempotency_key:
                return SagaId(saga_id)
        return None

    def inner_saga_plan_id(self, saga_id: SagaId) -> Optional[PlanId]:
        record = self.state.sagas.get(saga_id)
        return PlanId(record.plan_id) if record is not None else None

    def inner_saga_payload(self, saga_id: SagaId) -> Optional[SagaPayload]:
        record = self.state.sagas.get(saga_id)
        return record.payload if record is not None else None

    def inner_saga_deadline(self, saga_id: SagaId) -> Optional[int]:
        record = self.state.sagas.get(saga_id)
        return record.deadline_tick if record is not None else None

    def inner_saga_lease_ttl(self, saga_id: SagaId) -> Optional[int]:
        record = self.state.sagas.get(saga_id)
        return record.lease_ttl if record is not None else None

    def inner_account_saga_count(self, account_id: str) -> int:
        return self._account_count(account_id)

    def inner_max_active_sagas(self) -> int:
        return self.state.max_active_sagas

    def inner_max_per_account_sagas(self) -> int:
        return self.state.max_per_account_sagas

    def inner_pivot_completed(self, saga_id: SagaId) -> bool:
        record = self.state.sagas.get(saga_id)
        return record.pivot_completed if record is not None else False

    def inner_is_persistent(self) -> bool:
        return self.state.persistent

    def inner_completed_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        record = self.state.sagas.get(saga_id)
        return tuple(StepId(step_id) for step_id in record.completed) if record is not None else ()

    def inner_compensated_steps(self, saga_id: SagaId) -> Tuple[StepId, ...]:
        record = self.state.sagas.get(saga_id)
        return tuple(StepId(step_id) for step_id in record.compensated) if record is not None else ()

    def inner_active_saga_ids(self) -> Tuple[SagaId, ...]:
        return tuple(SagaId(saga_id) for saga_id, _ in self._active_records())

    def inner_queued_saga_ids(self) -> Tuple[SagaId, ...]:
        ordered = sorted(
            (-record.priority, saga_id)
            for saga_id, record in self.state.sagas.items()
            if record.status == SagaStatus.QUEUED
        )
        return tuple(SagaId(saga_id) for _, saga_id in ordered)

    def inner_queued_admissible_ids(
        self,
        max_active_sagas: int,
        max_per_account_sagas: int,
    ) -> Tuple[SagaId, ...]:
        capacity = max(0, max_active_sagas - len(self._active_records()))
        account_counts: dict[str, int] = {}
        for record in self.state.sagas.values():
            if record.status in _ACTIVE_STATUSES:
                account_id = record.payload.account_id
                account_counts[account_id] = account_counts.get(account_id, 0) + 1
        locked = set(self.inner_locked_resources())
        ordered = sorted(
            (-record.priority, saga_id, record)
            for saga_id, record in self.state.sagas.items()
            if record.status == SagaStatus.QUEUED
        )
        admitted: list[SagaId] = []
        for _, saga_id, record in ordered:
            if len(admitted) >= capacity:
                break
            if not self._deps_completed(record):
                continue
            account_id = record.payload.account_id
            if account_counts.get(account_id, 0) >= max_per_account_sagas:
                continue
            resources: Tuple[str, ...] = ()
            if record.isolation == IsolationLevel.SERIALIZABLE:
                resources = _payload_resources(record.payload)
                if set(resources) & locked:
                    continue
            account_counts[account_id] = account_counts.get(account_id, 0) + 1
            if resources:
                locked.update(resources)
            admitted.append(SagaId(saga_id))
        return tuple(admitted)

    def inner_plan_exists(self, plan_id: PlanId) -> bool:
        return plan_id in self.state.plans

    def inner_current_tick(self) -> int:
        return self.state.current_tick

    def inner_locked_resources(self) -> Tuple[str, ...]:
        locks: set[str] = set()
        for record in self.state.sagas.values():
            if record.status in _ACTIVE_STATUSES:
                locks.update(record.locks)
        return tuple(sorted(locks))


FakeSagaCoordinator = synthesize_fake(SagaCoordinatorFakeStateMachine)


def make_saga_coordinator_fake(state: Optional[SagaCoordinatorState] = None) -> Any:
    return FakeSagaCoordinator(state=state)


FakeSagaCoordinatorFuzzTest = compile_hypothesis_test_case(
    SagaCoordinatorFakeStateMachine,
    name="FakeSagaCoordinatorFuzzTest",
)


class TestSagaCoordinatorFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches not covered by fuzzing."""

    def setUp(self) -> None:
        self.fake = make_saga_coordinator_fake()

    def test_step_saga_advances_forward_wave(self) -> None:
        status = self.fake.step_saga(SagaId("saga-seed"))
        self.assertIn(status, (SagaStatus.RUNNING, SagaStatus.COMPLETED))

    def test_run_to_completion_reaches_terminal(self) -> None:
        status = self.fake.run_to_completion(SagaId("saga-seed"))
        self.assertEqual(status, SagaStatus.COMPLETED)

    def test_start_saga_admits_new_saga(self) -> None:
        status = self.fake.start_saga(
            SagaId("saga-new"),
            PlanId("plan-1"),
            IdempotencyKey("key-new"),
            _seed_payload(),
            0,
            (),
            IsolationLevel.READ_COMMITTED,
            None,
        )
        self.assertIn(status, (SagaStatus.PENDING, SagaStatus.QUEUED))

    def test_register_saga_plan(self) -> None:
        self.fake.register_saga_plan(_alternate_plan())

    def test_abort_saga_compensates(self) -> None:
        status = self.fake.abort_saga(SagaId("saga-seed"))
        self.assertIn(status, (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED))

    def test_requeue_failed_saga(self) -> None:
        plan = _seed_plan()
        state = SagaCoordinatorState(
            plans={"plan-1": plan},
            sagas={
                "saga-failed": SagaRecordState(
                    status=SagaStatus.FAILED,
                    plan_id="plan-1",
                    idempotency_key="key-failed",
                    payload=_seed_payload(),
                    completed=["hold"],
                )
            },
        )
        fake = make_saga_coordinator_fake(state=state)
        status = fake.requeue_failed_saga(SagaId("saga-failed"), 1)
        self.assertIn(status, (SagaStatus.COMPENSATING, SagaStatus.COMPENSATED))

    def test_recover_saga(self) -> None:
        status = self.fake.recover_saga(SagaId("saga-seed"))
        self.assertIn(status, (SagaStatus.PENDING, SagaStatus.RUNNING))

    def test_submit_saga_batch(self) -> None:
        request = SagaBatchItem(
            saga_id=SagaId("saga-batch"),
            plan_id=PlanId("plan-1"),
            idempotency_key=IdempotencyKey("key-batch"),
            payload=_seed_payload(),
        )
        statuses = self.fake.submit_saga_batch([request])
        self.assertEqual(len(statuses), 1)
        self.assertIn(statuses[0], (SagaStatus.PENDING, SagaStatus.QUEUED))

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:03:09Z
# LAST_CHANGED: 2026-11-19T22:00:29Z
# CHANGES:
# - [2026-11-19T21:37:41Z] [kind:new] [Lines: 4, 16-115, 120-153, 158-189, 191-230, 243-250, 256-257, 269-296, 300, 302, 312-318, 325-326, 339-351, 354-359, 369-378, 380, 383-386, 397-402, 405-416, 418-419, 421-430, 433-435, 438-448, 450-452, 454-461, 467-468, 483, 487-491, 493-495, 497-510, 512, 520-528, 531, 535-538, 541, 547-579, 602-609, 612-631, 633-647, 649-730, 732-778, 780-783, 788, 791-829, 833-834, 836-918, 929-961, 1004-1021, 1059-1152, del@115, del@270, del@9, del@11, del@12, del@14] Delta: Implement SagaCoordinator interface fake with plan validation, start/step/run/abort/requeue/tick/recover/batch transitions, state queries, and fuzz test. | Why: Provides pretense contract model for distributed saga coordination.
# - [2026-11-19T21:43:04Z] [kind:fix] [Lines: 10, 231-242, 297-299, 301, 319, 322-324, 352-353, 379, 396, 417, 420, 431-432, 436-437, 449, 453, 492, 496, 529-530, 539-540, 580-584, 593-594, 597-601, 648, 962-971, 988-989, 993-1003, del@297] Delta: Replace tautological idempotency/duplicate guards with key-owner checks; add quota, pivot-completed, and persistence guards with correct slug placement. | Why: Resolves pretense_spec_qa tautology and mismatched-slug feedback.
# - [2026-11-19T21:49:46Z] [kind:fix] [Lines: 13, 116-119, 190, 251, 253-255, 258-260, 262-263, 268, 303-311, 320-321, 327-328, 364-368, 381-382, 387-389, 395, 403-404, 462-464, 478, 484-486, 511, 513-519, 532-534, 542-546, 585-590, 595-596, 610, 972-983, 990-992, 1022, 1024-1026, 1028-1033, 1035-1039, 1043-1048, 1054, del@395, del@115, del@270, del@297] Delta: Add IO-fault state preservation, batch key-conflict guard, idempotent plan/payload mismatch check, disjoint pivots, replay quota exemption, and stronger step/tick/configure postconditions. | Why: Resolves pretense_spec_qa weakened-postcondition and missing-guard feedback.
# - [2026-11-19T21:56:07Z] [kind:fix] [Lines: 154-157, 329-330, 363, 465-466, 469-477, 479-482, 591-592, 632, 731, 779, 784-787, 789-790, 830-832, 835, 919-928, 984-987, 1034, 1049-1053, 1055-1056, del@395] Delta: Include lease-TTL expiry in advance_tick expected set and allow COMPENSATING seals; enforce SERIALIZABLE lock permits plus priority/lock-aware admission; require real step progress. | Why: Resolves pretense_spec_qa lease-expiry, lock-admission, and step-progress feedback.
# - [2026-11-19T22:00:29Z] [kind:fix] [Lines: 252, 261, 264-267, 331-338, 360-362, 390-394, 611, 1023, 1027, 1040-1042, 1057-1058] Delta: Allow compensation-failure seals in step progress; assert exact priority-ordered admitted ids; enforce deterministic start admission (PENDING when capacity/deps/locks permit, else QUEUED). | Why: Resolves pretense_spec_qa step-progress, priority-identity, and admission-outcome feedback.
# PRE_REQ_AUDIT: 2026-11-19T22:03:09Z
# --- END AUTOFAB METADATA ---

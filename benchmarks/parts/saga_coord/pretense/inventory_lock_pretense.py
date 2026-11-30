"""Pretense interface state machine, fake, and fuzzing for inventory_lock."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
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


class InventoryLockStateMachine(StateMachine[Any]):
    """Stateless interface state machine for InventoryLock."""

    def inner_available_stock(self, sku: SkuId) -> int:
        ...

    def inner_lease_exists(self, lease_id: LeaseId) -> bool:
        ...

    def inner_lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        ...

    def inner_lease_quantity(self, lease_id: LeaseId) -> int:
        ...

    def inner_lease_ttl(self, lease_id: LeaseId) -> int:
        ...

    def inner_is_healthy(self) -> bool:
        ...

    def inner_lease_sku(self, lease_id: LeaseId) -> Optional[SkuId]:
        ...

    def inner_lease_ids_with_status(self, status: LeaseStatus) -> Tuple[LeaseId, ...]:
        ...

    def inner_reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        ...

    def inner_commit(self, lease_id: LeaseId) -> LeaseRecord:
        ...

    def inner_release(self, lease_id: LeaseId) -> LeaseRecord:
        ...

    def inner_extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        ...

    @transition(InventoryLock.reserve)
    def reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        valid(lease_id, lambda: tuple(lid for lid in (LeaseId("l1"), LeaseId("l2"), LeaseId("l3"), LeaseId("l4"), LeaseId("l5"), LeaseId("l6")) if not self.inner_lease_exists(lid)))
        valid(sku, lambda: (SkuId("sku-1"), SkuId("sku-2")))
        valid(quantity, lambda: tuple(q for q in (1, 2, 5) if q <= self.inner_available_stock(sku)))
        invalid(quantity, lambda: (0, -2))
        valid(ttl_ticks, lambda: (10, 30))
        invalid(ttl_ticks, lambda: (0, -5))
        require_arg(quantity > 0 and ttl_ticks > 0, error=InvalidQuantityError)  # [slug:inventory_lock.reserve.invalid_quantity]
        require_arg(not self.inner_lease_exists(lease_id), error=DuplicateLeaseError)  # [slug:inventory_lock.reserve.duplicate_lease]
        require_arg(self.inner_available_stock(sku) >= quantity, error=OutOfStockError)  # [slug:inventory_lock.reserve.out_of_stock]
        before_stock = self.inner_available_stock(sku)
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.reserve.timeout]
        ret = self.inner_reserve(lease_id, sku, quantity, ttl_ticks)
        after_stock = self.inner_available_stock(sku)
        after_status = self.inner_lease_status(lease_id)
        assert after_stock == before_stock - quantity  # [slug:inventory_lock.reserve.reserved]
        assert after_status == LeaseStatus.RESERVED
        assert ret.lease_id == lease_id  # [slug:inventory_lock.reserve.return]
        assert ret.status == LeaseStatus.RESERVED
        with whenRaised(LockTimeoutException):
            assert self.inner_available_stock(sku) == before_stock
            assert not self.inner_lease_exists(lease_id)
        return ret

    @transition(InventoryLock.commit)
    def commit(self, lease_id: LeaseId) -> LeaseRecord:
        valid(lease_id, lambda: self.inner_lease_ids_with_status(LeaseStatus.RESERVED))
        invalid(lease_id, lambda: (LeaseId("missing"),))
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.commit.unknown_lease]
        require_arg(self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED, error=LeaseExpiredError)  # [slug:inventory_lock.commit.expired]
        require_arg(self.inner_lease_status(lease_id) == LeaseStatus.RESERVED, error=InvalidLeaseStateError)  # [slug:inventory_lock.commit.invalid_state]
        before_status = self.inner_lease_status(lease_id)
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.commit.timeout]
        ret = self.inner_commit(lease_id)
        after_status = self.inner_lease_status(lease_id)
        assert after_status == LeaseStatus.COMMITTED  # [slug:inventory_lock.commit.committed]
        assert ret.status == LeaseStatus.COMMITTED
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_status(lease_id) == before_status
        return ret

    @transition(InventoryLock.release)
    def release(self, lease_id: LeaseId) -> LeaseRecord:
        valid(lease_id, lambda: self.inner_lease_ids_with_status(LeaseStatus.RESERVED))
        invalid(lease_id, lambda: (LeaseId("missing"),))
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.release.unknown_lease]
        require_arg(self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED, error=LeaseExpiredError)  # [slug:inventory_lock.release.expired]
        require_arg(self.inner_lease_status(lease_id) == LeaseStatus.RESERVED, error=InvalidLeaseStateError)  # [slug:inventory_lock.release.invalid_state]
        sku = self.inner_lease_sku(lease_id)
        qty = self.inner_lease_quantity(lease_id)
        before_stock = self.inner_available_stock(sku) if sku is not None else 0
        before_status = self.inner_lease_status(lease_id)
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.release.timeout]
        ret = self.inner_release(lease_id)
        after_stock = self.inner_available_stock(sku) if sku is not None else 0
        after_status = self.inner_lease_status(lease_id)
        assert after_stock == before_stock + qty  # [slug:inventory_lock.release.released]
        assert after_status == LeaseStatus.RELEASED
        assert ret.status == LeaseStatus.RELEASED  # [slug:inventory_lock.release.return]
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_status(lease_id) == before_status
            assert (self.inner_available_stock(sku) if sku is not None else 0) == before_stock
        return ret

    @transition(InventoryLock.extend_lease)
    def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        valid(lease_id, lambda: self.inner_lease_ids_with_status(LeaseStatus.RESERVED))
        invalid(lease_id, lambda: (LeaseId("missing"),))
        valid(extra_ticks, lambda: (5, 15))
        invalid(extra_ticks, lambda: (0, -3))
        require_arg(extra_ticks > 0, error=InvalidQuantityError)  # [slug:inventory_lock.extend_lease.invalid_quantity]
        require_arg(self.inner_lease_exists(lease_id), error=UnknownLeaseError)  # [slug:inventory_lock.extend_lease.unknown_lease]
        require_arg(self.inner_lease_status(lease_id) != LeaseStatus.EXPIRED, error=LeaseExpiredError)  # [slug:inventory_lock.extend_lease.expired]
        require_arg(self.inner_lease_status(lease_id) == LeaseStatus.RESERVED, error=InvalidLeaseStateError)  # [slug:inventory_lock.extend_lease.invalid_state]
        before_ttl = self.inner_lease_ttl(lease_id)
        require_env(self.inner_is_healthy(), LockTimeoutException)  # [slug:inventory_lock.extend_lease.timeout]
        ret = self.inner_extend_lease(lease_id, extra_ticks)
        after_ttl = self.inner_lease_ttl(lease_id)
        assert after_ttl == before_ttl + extra_ticks  # [slug:inventory_lock.extend_lease.extended]
        assert ret.ttl_ticks == before_ttl + extra_ticks
        with whenRaised(LockTimeoutException):
            assert self.inner_lease_ttl(lease_id) == before_ttl
        return ret


@dataclass
class InventoryLockState:
    stock: Dict[str, int] = field(default_factory=dict)
    leases: Dict[str, LeaseRecord] = field(default_factory=dict)
    healthy: bool = True


class InventoryLockFakeStateMachine(InventoryLockStateMachine):
    """Stateful in-memory fake for InventoryLock."""

    def make_initial_state(self) -> InventoryLockState:
        return InventoryLockState(
            stock={"sku-1": 50, "sku-2": 30},
            leases={},
            healthy=True,
        )

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.stock = {"sku-1": 50, "sku-2": 30}
        self.state.leases = {
            "l_seed": LeaseRecord(LeaseId("l_seed"), SkuId("sku-1"), 3, 20, LeaseStatus.RESERVED),
        }
        self.state.healthy = True

    @transition.seeding()
    def seed_expired_lease(self) -> None:
        self.state.leases["l_exp"] = LeaseRecord(
            LeaseId("l_exp"), SkuId("sku-1"), 2, 1, LeaseStatus.EXPIRED
        )

    @transition.seeding()
    def seed_unhealthy(self) -> None:
        self.state.healthy = False

    @transition.seeding()
    def seed_healthy(self) -> None:
        self.state.healthy = True

    def inner_available_stock(self, sku: SkuId) -> int:
        return self.state.stock.get(str(sku), 0)

    def inner_lease_exists(self, lease_id: LeaseId) -> bool:
        return str(lease_id) in self.state.leases

    def inner_lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        rec = self.state.leases.get(str(lease_id))
        return rec.status if rec is not None else None

    def inner_lease_quantity(self, lease_id: LeaseId) -> int:
        rec = self.state.leases.get(str(lease_id))
        return rec.quantity if rec is not None else 0

    def inner_lease_ttl(self, lease_id: LeaseId) -> int:
        rec = self.state.leases.get(str(lease_id))
        return rec.ttl_ticks if rec is not None else 0

    def inner_is_healthy(self) -> bool:
        return self.state.healthy

    def inner_lease_sku(self, lease_id: LeaseId) -> Optional[SkuId]:
        rec = self.state.leases.get(str(lease_id))
        return rec.sku if rec is not None else None

    def inner_lease_ids_with_status(self, status: LeaseStatus) -> Tuple[LeaseId, ...]:
        return tuple(
            LeaseId(lid)
            for lid in sorted(self.state.leases.keys())
            if self.state.leases[lid].status == status
        )

    def inner_reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        self.state.stock[str(sku)] = self.state.stock.get(str(sku), 0) - quantity
        rec = LeaseRecord(lease_id, sku, quantity, ttl_ticks, LeaseStatus.RESERVED)
        self.state.leases[str(lease_id)] = rec
        return rec

    def inner_commit(self, lease_id: LeaseId) -> LeaseRecord:
        rec = self.state.leases[str(lease_id)]
        updated = LeaseRecord(rec.lease_id, rec.sku, rec.quantity, rec.ttl_ticks, LeaseStatus.COMMITTED)
        self.state.leases[str(lease_id)] = updated
        return updated

    def inner_release(self, lease_id: LeaseId) -> LeaseRecord:
        rec = self.state.leases[str(lease_id)]
        self.state.stock[str(rec.sku)] = self.state.stock.get(str(rec.sku), 0) + rec.quantity
        updated = LeaseRecord(rec.lease_id, rec.sku, rec.quantity, rec.ttl_ticks, LeaseStatus.RELEASED)
        self.state.leases[str(lease_id)] = updated
        return updated

    def inner_extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        rec = self.state.leases[str(lease_id)]
        updated = LeaseRecord(rec.lease_id, rec.sku, rec.quantity, rec.ttl_ticks + extra_ticks, rec.status)
        self.state.leases[str(lease_id)] = updated
        return updated


FakeInventoryLock = synthesize_fake(InventoryLockFakeStateMachine)


def make_inventory_lock_fake(state: Optional[InventoryLockState] = None) -> Any:
    return FakeInventoryLock(state=state)


FakeInventoryLockFuzzTest = compile_hypothesis_test_case(
    InventoryLockFakeStateMachine,
    name="FakeInventoryLockFuzzTest",
)


class TestInventoryLockFake(unittest.TestCase):
    """Deterministic unit checks for FakeInventoryLock transitions."""

    def test_reserve_extend_commit_and_release(self) -> None:
        fake_inv = make_inventory_lock_fake()
        rec1 = fake_inv.reserve(LeaseId("l1"), SkuId("sku-1"), 5, 20)
        assert rec1.status == LeaseStatus.RESERVED
        ext1 = fake_inv.extend_lease(LeaseId("l1"), 10)
        assert ext1.ttl_ticks == 30
        com1 = fake_inv.commit(LeaseId("l1"))
        assert com1.status == LeaseStatus.COMMITTED
        rec2 = fake_inv.reserve(LeaseId("l2"), SkuId("sku-1"), 4, 15)
        assert rec2.status == LeaseStatus.RESERVED
        rel2 = fake_inv.release(LeaseId("l2"))
        assert rel2.status == LeaseStatus.RELEASED

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

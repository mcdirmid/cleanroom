"""Low-level interface specification for inventory_lock."""

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

SkuId = NewType("SkuId", str)
LeaseId = NewType("LeaseId", str)


class LeaseStatus(Enum):
    """Lifecycle status of a SKU reservation lease."""

    RESERVED = "reserved"
    COMMITTED = "committed"
    RELEASED = "released"
    EXPIRED = "expired"


@data_type
@dataclass(frozen=True)
class LeaseRecord:
    """Immutable record describing a SKU reservation lease.

    Args:
        lease_id: Unique lease identifier.
        sku: Target SKU identifier.
        quantity: Positive reserved quantity.
        ttl_ticks: Positive remaining lease duration in ticks.
        status: Current lease lifecycle status.
    """

    lease_id: LeaseId
    sku: SkuId
    quantity: int
    ttl_ticks: int
    status: LeaseStatus


@data_type
class InventoryLockError(PretenseSpecificationError):
    """Base contract error for inventory lock operations."""


@data_type
class InvalidQuantityError(InventoryLockError):
    """Raised when quantity, ttl_ticks, or extra_ticks is not positive."""


@data_type
class DuplicateLeaseError(InventoryLockError):
    """Raised when reserving with an already-registered lease_id."""


@data_type
class OutOfStockError(InventoryLockError):
    """Raised when available stock for sku is below the requested quantity."""


@data_type
class UnknownLeaseError(InventoryLockError):
    """Raised when referencing an unregistered lease_id."""


@data_type
class LeaseExpiredError(InventoryLockError):
    """Raised when operating on an expired lease."""


@data_type
class InvalidLeaseStateError(InventoryLockError):
    """Raised when a lease transition is incompatible with its current status."""


@data_type
class LockTimeoutException(Exception):
    """Operational exception raised when sharded lock acquisition times out."""


@poly_type
class InventoryLock(InTier[SystemTier], Protocol):
    """Sharded SKU reservation service in the system tier."""

    @operation
    def reserve(
        self,
        lease_id: LeaseId,
        sku: SkuId,
        quantity: int,
        ttl_ticks: int,
    ) -> LeaseRecord:
        """Reserve SKU stock under a time-bounded lease.

        PRECONDITIONS:
            - [slug:inventory_lock.reserve.invalid_quantity]: WHEN quantity <= 0 or ttl_ticks <= 0, MUST raise InvalidQuantityError.
            - [slug:inventory_lock.reserve.duplicate_lease]: WHEN self.lease_exists(lease_id), MUST raise DuplicateLeaseError.
            - [slug:inventory_lock.reserve.out_of_stock]: WHEN self.available_stock(sku) < quantity, MUST raise OutOfStockError.

        POSTCONDITIONS:
            - [slug:inventory_lock.reserve.timeout]: WHEN not self.is_healthy(), MUST raise LockTimeoutException leaving stock and leases unchanged.
            - [slug:inventory_lock.reserve.reserved]: MUST deduct quantity from available_stock(sku) and record lease_id in RESERVED status.
            - [slug:inventory_lock.reserve.return]: MUST return the created LeaseRecord.
        """
        ...

    @operation
    def commit(self, lease_id: LeaseId) -> LeaseRecord:
        """Commit a reserved SKU lease.

        PRECONDITIONS:
            - [slug:inventory_lock.commit.unknown_lease]: WHEN not self.lease_exists(lease_id), MUST raise UnknownLeaseError.
            - [slug:inventory_lock.commit.expired]: WHEN self.lease_status(lease_id) == LeaseStatus.EXPIRED, MUST raise LeaseExpiredError.
            - [slug:inventory_lock.commit.invalid_state]: WHEN self.lease_status(lease_id) != LeaseStatus.RESERVED, MUST raise InvalidLeaseStateError.

        POSTCONDITIONS:
            - [slug:inventory_lock.commit.timeout]: WHEN not self.is_healthy(), MUST raise LockTimeoutException leaving lease status unchanged.
            - [slug:inventory_lock.commit.committed]: MUST transition lease_id to COMMITTED status and return the updated LeaseRecord.
        """
        ...

    @operation
    def release(self, lease_id: LeaseId) -> LeaseRecord:
        """Release a reserved SKU lease back to available stock.

        PRECONDITIONS:
            - [slug:inventory_lock.release.unknown_lease]: WHEN not self.lease_exists(lease_id), MUST raise UnknownLeaseError.
            - [slug:inventory_lock.release.expired]: WHEN self.lease_status(lease_id) == LeaseStatus.EXPIRED, MUST raise LeaseExpiredError.
            - [slug:inventory_lock.release.invalid_state]: WHEN self.lease_status(lease_id) != LeaseStatus.RESERVED, MUST raise InvalidLeaseStateError.

        POSTCONDITIONS:
            - [slug:inventory_lock.release.timeout]: WHEN not self.is_healthy(), MUST raise LockTimeoutException leaving stock and lease status unchanged.
            - [slug:inventory_lock.release.released]: MUST restore lease_quantity(lease_id) to available_stock and transition lease_id to RELEASED status.
            - [slug:inventory_lock.release.return]: MUST return the updated LeaseRecord.
        """
        ...

    @operation
    def extend_lease(self, lease_id: LeaseId, extra_ticks: int) -> LeaseRecord:
        """Extend the TTL of a reserved SKU lease.

        PRECONDITIONS:
            - [slug:inventory_lock.extend_lease.invalid_quantity]: WHEN extra_ticks <= 0, MUST raise InvalidQuantityError.
            - [slug:inventory_lock.extend_lease.unknown_lease]: WHEN not self.lease_exists(lease_id), MUST raise UnknownLeaseError.
            - [slug:inventory_lock.extend_lease.expired]: WHEN self.lease_status(lease_id) == LeaseStatus.EXPIRED, MUST raise LeaseExpiredError.
            - [slug:inventory_lock.extend_lease.invalid_state]: WHEN self.lease_status(lease_id) != LeaseStatus.RESERVED, MUST raise InvalidLeaseStateError.

        POSTCONDITIONS:
            - [slug:inventory_lock.extend_lease.timeout]: WHEN not self.is_healthy(), MUST raise LockTimeoutException leaving lease TTL unchanged.
            - [slug:inventory_lock.extend_lease.extended]: MUST increase ttl_ticks of lease_id by extra_ticks and return the updated LeaseRecord.
        """
        ...

    @test_only
    @operation
    def available_stock(self, sku: SkuId) -> int:
        """Return available stock units for sku."""
        ...

    @test_only
    @operation
    def lease_exists(self, lease_id: LeaseId) -> bool:
        """Return True when lease_id is registered."""
        ...

    @test_only
    @operation
    def lease_status(self, lease_id: LeaseId) -> Optional[LeaseStatus]:
        """Return current LeaseStatus for lease_id, or None when unknown."""
        ...

    @test_only
    @operation
    def lease_quantity(self, lease_id: LeaseId) -> int:
        """Return reserved quantity for lease_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def lease_ttl(self, lease_id: LeaseId) -> int:
        """Return remaining ttl_ticks for lease_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def is_healthy(self) -> bool:
        """Return True when sharded lock acquisition is healthy."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
# --- END AUTOFAB METADATA ---

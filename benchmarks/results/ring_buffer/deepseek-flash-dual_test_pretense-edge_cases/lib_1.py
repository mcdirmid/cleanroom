# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_202032_deepseek-flash_ring_buffer_dual_test_pretense
# Timestamp: 2026-11-20T20:20:32.458323+00:00
# Benchmark Task: ring_buffer
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 351,884
#   Cached Inbound Tokens:   11,796,734
#   Outbound Tokens:         196,548
#   Total Tokens:            12,345,166
#   Financial Cost ($USD):   $0.2061
#   Wall Clock Duration:     1169.36s
#   Step Latencies (s):      [61.7, 130.4, 235.9, 108.6, 31.0, 52.0, 258.1, 30.9, 23.0, 57.3, 35.9, 51.8, 72.6, 104.2, 31.0, 20.8, 23.5, 54.5, 52.2, 51.7, 41.4, 20.5]
#   Role Execution Rounds:   cross_qa_tp: 3, dual_baseline_a: 5, dual_pretense_baseline: 3, dual_pretense_spec_qa: 3, dual_spec_qa_a: 5, edge_cases: 3 (Total: 22)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       16
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: ring_buffer.py ===
"""Bounded circular ring buffer interface with overwrite eviction."""

from __future__ import annotations

from typing import Any, List, Optional, Protocol

from pretense import PretenseSpecificationError, test_only
from support.lib.framework import data_type, operation, poly_type


@data_type
class BufferError(PretenseSpecificationError):
    """Base exception for all ring buffer operations."""


@data_type
class BufferEmptyError(BufferError):
    """Raised when attempting to pop or read from an empty ring buffer."""


@poly_type
class RingBuffer(Protocol):
    """Bounded circular first-in first-out buffer with overwrite eviction."""

    @property
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        ...

    @property
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        ...

    @operation
    def push(self, item: Any) -> Optional[Any]:
        """Append an item, returning the evicted oldest item when full."""
        ...

    @operation
    def pop(self) -> Any:
        """Remove and return the oldest item, raising when empty."""
        ...

    @operation
    def clear(self) -> None:
        """Remove all items and reset the stored size to zero."""
        ...

    @operation
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Return a fresh non-destructive snapshot in FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T20:38:54Z
# LAST_CHANGED: 2026-11-20T20:38:54Z
# CHANGES:
# - [2026-11-20T20:38:54Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T20:38:54Z
# QA_AUDIT: 2026-11-20T20:38:54Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Concrete bounded circular ring buffer realization."""

from __future__ import annotations

from typing import Any, List, Optional

from pretense import test_only
from support.lib.framework import operation, override
from support.lib.lifecycle import singleton

from ring_buffer.lib_a import ring_buffer


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of a bounded circular FIFO buffer."""

    tier = "system"

    def __init__(self) -> None:
        self._capacity = 10
        # Items are held in oldest-to-newest arrival order so index zero is always oldest.
        self._items: List[Any] = []

    @property
    @override
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        return self._capacity

    @property
    @override
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        return len(self._items)

    @operation
    @override
    def push(self, item: Any) -> Optional[Any]:
        """Append an item, evicting the oldest item when the buffer is full."""
        # With spare capacity the item is simply stored and nothing is evicted.
        if len(self._items) < self._capacity:
            self._items.append(item)
            return None
        # At saturation the oldest arrival is removed before the new item is appended.
        evicted = self._items.pop(0)
        self._items.append(item)
        return evicted

    @operation
    @override
    def pop(self) -> Any:
        """Remove and return the oldest item, raising when the buffer is empty."""
        if not self._items:
            raise ring_buffer.BufferEmptyError("Ring buffer is empty")
        return self._items.pop(0)

    @operation
    @override
    def clear(self) -> None:
        """Remove all items and reset the stored size to zero."""
        self._items.clear()

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Return a fresh non-destructive snapshot in FIFO arrival order."""
        return list(self._items)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T20:39:45Z
# LAST_CHANGED: 2026-11-20T20:38:54Z
# CHANGES:
# - [2026-11-20T20:38:54Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T20:38:54Z
# CROSS_QA_AUDIT: 2026-11-20T20:39:45Z
# QA_AUDIT: 2026-11-20T20:38:54Z
# TEST_REQ_AUDIT: 2026-11-20T20:38:59Z
# --- END AUTOFAB METADATA ---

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
"""Library interface for a bounded circular first-in first-out ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only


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
        """Appends an item to the circular buffer with overwrite eviction on saturation.

        Args:
            item: Item to store into the buffer.

        Returns:
            The evicted oldest item if the buffer was full, or None if space was available.
        """
        ...

    @operation
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer.

        Returns:
            The oldest item stored in the buffer.

        Raises:
            BufferEmptyError: If the circular buffer contains zero items.
        """
        ...

    @operation
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        ...

    @operation
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns a non-destructive snapshot of active items in FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T20:37:01Z
# LAST_CHANGED: 2026-11-20T20:37:01Z
# CHANGES:
# - [2026-11-20T20:37:01Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T20:37:01Z
# QA_AUDIT: 2026-11-20T20:37:01Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Concrete bounded circular first-in first-out ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import singleton

from ring_buffer_deepseek_flash_2.parts.ring_buffer.lib_b import ring_buffer


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of a bounded circular FIFO buffer.

    The buffer starts empty with a fixed default capacity of ten items and
    retains the most recent items once saturated, evicting the oldest arrival.
    """

    tier: str = "system"

    def __init__(self) -> None:
        self._capacity = 10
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
        """Appends an item, evicting and returning the oldest item when saturated."""
        # Space remains: retain the new item and report that nothing was evicted.
        if len(self._items) < self._capacity:
            self._items.append(item)
            return None
        # Saturated: drop the oldest arrival before storing the newest one.
        evicted = self._items.pop(0)
        self._items.append(item)
        return evicted

    @operation
    @override
    def pop(self) -> Any:
        """Removes and returns the oldest item, rejecting an empty buffer."""
        if not self._items:
            raise ring_buffer.BufferEmptyError("cannot pop from an empty ring buffer")
        return self._items.pop(0)

    @operation
    @override
    def clear(self) -> None:
        """Removes all stored items and resets the size to zero."""
        self._items.clear()

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns a fresh list of stored items in FIFO arrival order."""
        return list(self._items)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T20:39:45Z
# LAST_CHANGED: 2026-11-20T20:37:01Z
# CHANGES:
# - [2026-11-20T20:37:01Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T20:37:01Z
# CROSS_QA_AUDIT: 2026-11-20T20:39:45Z
# PRE_REQ_AUDIT: 2026-11-20T20:37:09Z
# QA_AUDIT: 2026-11-20T20:37:01Z
# --- END AUTOFAB METADATA ---

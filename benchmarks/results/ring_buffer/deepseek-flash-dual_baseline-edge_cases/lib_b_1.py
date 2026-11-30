# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_193054_deepseek-flash_ring_buffer_dual_baseline
# Timestamp: 2026-11-20T19:30:54.109395+00:00
# Benchmark Task: ring_buffer
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 181,299
#   Cached Inbound Tokens:   4,809,344
#   Outbound Tokens:         89,627
#   Total Tokens:            5,080,270
#   Financial Cost ($USD):   $0.0954
#   Wall Clock Duration:     475.90s
#   Step Latencies (s):      [61.6, 113.7, 30.9, 201.9, 58.9, 77.7, 31.0, 122.7, 44.0, 33.4, 20.5, 10.0]
#   Role Execution Rounds:   cross_qa: 1, dual_baseline_a: 2, dual_baseline_b: 1, dual_spec_qa_a: 3, dual_spec_qa_b: 4, edge_cases: 1 (Total: 12)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       44
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: ring_buffer.py ===
"""Interface specification for a bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional, Protocol

from support.lib.framework import operation, poly_type, test_only


class BufferError(Exception):
    """Base exception for all ring buffer operations."""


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
# LAST_CLEANED: 2026-11-20T19:34:13Z
# LAST_CHANGED: 2026-11-20T19:34:13Z
# CHANGES:
# - [2026-11-20T19:34:13Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T19:34:13Z
# QA_AUDIT: 2026-11-20T19:34:13Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Concrete realization of a bounded circular first-in first-out ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional

from support.lib.framework import operation, override
from support.lib.lifecycle import singleton

from . import ring_buffer

_DEFAULT_CAPACITY = 10


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Bounded circular FIFO buffer initialized empty with default capacity 10."""

    tier = "system"

    def __init__(self) -> None:
        self._capacity = _DEFAULT_CAPACITY
        self._slots: List[Any] = [None] * self._capacity
        self._head = 0
        self._count = 0

    @property
    @override
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        return self._capacity

    @property
    @override
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        return self._count

    @operation
    @override
    def push(self, item: Any) -> Optional[Any]:
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        if self._count < self._capacity:
            # Store at the next free slot beyond the current newest item.
            index = (self._head + self._count) % self._capacity
            self._slots[index] = item
            self._count += 1
            return None

        # The buffer is saturated, so the oldest item is overwritten by the new arrival.
        evicted = self._slots[self._head]
        self._slots[self._head] = item
        self._head = (self._head + 1) % self._capacity
        return evicted

    @operation
    @override
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        if self._count == 0:
            raise ring_buffer.BufferEmptyError("Ring buffer is empty")

        item = self._slots[self._head]
        self._slots[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._count -= 1
        return item

    @operation
    @override
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        self._slots = [None] * self._capacity
        self._head = 0
        self._count = 0

    @operation
    @override
    def snapshot_items(self) -> List[Any]:
        """Returns a non-destructive snapshot of active items in FIFO arrival order."""
        # Walk from the oldest slot toward the newest arrival without moving cursors.
        return [
            self._slots[(self._head + offset) % self._capacity]
            for offset in range(self._count)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T19:38:44Z
# LAST_CHANGED: 2026-11-20T19:34:13Z
# CHANGES:
# - [2026-11-20T19:34:13Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T19:34:13Z
# CROSS_QA_AUDIT: 2026-11-20T19:38:44Z
# QA_AUDIT: 2026-11-20T19:34:13Z
# TEST_REQ_AUDIT: 2026-11-20T19:38:02Z
# --- END AUTOFAB METADATA ---

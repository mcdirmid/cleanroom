# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261130_191206_gemini-flash_ring_buffer_dual_baseline
# Timestamp: 2026-11-30T19:12:06.714396+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: dual_baseline
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 293,141
#   Cached Inbound Tokens:   1,580,366
#   Outbound Tokens:         52,162
#   Total Tokens:            1,925,669
#   Financial Cost ($USD):   $0.9495
#   Wall Clock Duration:     292.96s
#   Step Latencies (s):      []
#   Role Execution Rounds:   cross_qa_a: 2, cross_qa_b: 2, dual_baseline_a: 1, dual_baseline_b: 1, dual_spec_qa_a: 1, dual_spec_qa_b: 1 (Total: 8)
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
"""Low-level interface definitions for bounded circular ring buffer."""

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
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        ...

    @operation
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        ...

    @operation
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        ...

    @operation
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:15:08Z
# LAST_CHANGED: 2026-11-30T19:15:08Z
# CHANGES:
# - [2026-11-30T19:15:08Z] [kind:behavior] [Lines: NEW] Delta: New file (6 symbols): RingBuffer.capacity, RingBuffer.clear, RingBuffer.pop, RingBuffer.push, RingBuffer.size, RingBuffer.snapshot_items
# COVERAGE_AUDIT: 2026-11-30T19:15:08Z
# QA_AUDIT: 2026-11-30T19:15:08Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Implementation of bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional
from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import singleton
from . import ring_buffer


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of bounded circular FIFO buffer."""

    tier: str = "system"

    def __init__(self) -> None:
        """Initializes an empty circular buffer with default capacity 10."""
        self._capacity: int = 10
        self._buffer: List[Any] = [None] * self._capacity
        self._head: int = 0
        self._size: int = 0

    @property
    @override
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        return self._capacity

    @property
    @override
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        return self._size

    @operation
    @override
    def push(self, item: Any) -> Optional[Any]:
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        if self._size == self._capacity:
            # Buffer is saturated; evict oldest item at head and advance head.
            evicted = self._buffer[self._head]
            self._buffer[self._head] = item
            self._head = (self._head + 1) % self._capacity
            return evicted
        # Space is available; place new item at circular tail and grow size.
        tail = (self._head + self._size) % self._capacity
        self._buffer[tail] = item
        self._size += 1
        return None

    @operation
    @override
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        if self._size == 0:
            raise ring_buffer.BufferEmptyError("Cannot pop from an empty ring buffer.")
        item = self._buffer[self._head]
        self._buffer[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    @operation
    @override
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        self._buffer = [None] * self._capacity
        self._head = 0
        self._size = 0

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        return [
            self._buffer[(self._head + offset) % self._capacity]
            for offset in range(self._size)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:16:53Z
# LAST_CHANGED: 2026-11-30T19:15:08Z
# CHANGES:
# - [2026-11-30T19:15:08Z] [kind:behavior] [Lines: NEW] Delta: New file (7 symbols): RingBuffer.__init__, RingBuffer.capacity, RingBuffer.clear, RingBuffer.pop, RingBuffer.push, RingBuffer.size
# COVERAGE_AUDIT: 2026-11-30T19:15:08Z
# CROSS_QA_A_AUDIT: 2026-11-30T19:16:52Z
# CROSS_QA_B_AUDIT: 2026-11-30T19:16:53Z
# QA_AUDIT: 2026-11-30T19:15:08Z
# TEST_REQ_AUDIT: 2026-11-30T19:15:27Z
# --- END AUTOFAB METADATA ---

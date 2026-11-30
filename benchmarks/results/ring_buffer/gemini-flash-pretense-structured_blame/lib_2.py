# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261130_190626_gemini-flash_ring_buffer_pretense
# Timestamp: 2026-11-30T19:06:26.099320+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 326,473
#   Cached Inbound Tokens:   1,903,219
#   Outbound Tokens:         58,437
#   Total Tokens:            2,288,129
#   Financial Cost ($USD):   $1.0707
#   Wall Clock Duration:     332.86s
#   Step Latencies (s):      []
#   Role Execution Rounds:   lib: 1, pretense:implementation: 1, pretense:interface: 1, pretense_coverage: 1, pretense_qa: 1, pretense_spec_qa: 2 (Total: 7)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: ring_buffer.py ===
"""Interface specification for bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import operation, poly_type, test_only


class BufferError(PretenseSpecificationError):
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
# LAST_CLEANED: 2026-11-30T19:07:11Z
# LAST_CHANGED: 2026-11-30T19:09:03Z
# CHANGES:
# - [2026-11-30T19:09:03Z] [kind:new] [Lines: 1-2, 5, 7-52] [Scope: BufferError,BufferEmptyError,RingBuffer] Delta: Implement BufferError, BufferEmptyError, and RingBuffer protocol with capacity, size, push, pop, clear, and snapshot_items | Why: Initial interface module realization from low/ring_buffer.pyi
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
    """Concrete realization of bounded circular FIFO buffer with default capacity 10."""

    tier: str = "system"

    def __init__(self) -> None:
        """Initialize an empty circular ring buffer with default capacity 10."""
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
        """Append an item to the buffer, evicting the oldest item if full."""
        if self._size < self._capacity:
            # Store new item at the next available tail slot and advance size.
            tail = (self._head + self._size) % self._capacity
            self._buffer[tail] = item
            self._size += 1
            return None

        # Buffer is at capacity: evict oldest item at head and overwrite in place.
        evicted = self._buffer[self._head]
        self._buffer[self._head] = item
        self._head = (self._head + 1) % self._capacity
        return evicted

    @operation
    @override
    def pop(self) -> Any:
        """Remove and return the oldest item, raising BufferEmptyError if empty."""
        if self._size == 0:
            raise ring_buffer.BufferEmptyError("Cannot pop from an empty ring buffer.")

        # Retrieve oldest item at head, clear slot reference, and advance head.
        item = self._buffer[self._head]
        self._buffer[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    @operation
    @override
    def clear(self) -> None:
        """Remove all items from the circular buffer and reset size to zero."""
        self._buffer = [None] * self._capacity
        self._head = 0
        self._size = 0

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Return a fresh list of stored items in FIFO arrival order."""
        return [
            self._buffer[(self._head + offset) % self._capacity]
            for offset in range(self._size)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:11:51Z
# LAST_CHANGED: 2026-11-30T19:08:50Z
# CHANGES:
# - [2026-11-30T19:08:50Z] [kind:new] [Lines: 1-2, 5, 7-85] [Scope: RingBuffer] Delta: Implement @singleton RingBuffer with capacity 10, FIFO circular buffer, overwrite eviction on push, BufferEmptyError on empty pop, clear, and snapshot_items | Why: Initial concrete implementation from low/ring_buffer_impl.pyi
# PRETENSE_COVERAGE_AUDIT: 2026-11-30T19:11:51Z
# PRETENSE_QA_AUDIT: 2026-11-30T19:11:28Z
# --- END AUTOFAB METADATA ---

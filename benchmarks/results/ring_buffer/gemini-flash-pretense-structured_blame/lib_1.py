# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_224033_gemini-flash_ring_buffer_pretense
# Timestamp: 2026-11-19T22:40:33.119779+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 336,145
#   Cached Inbound Tokens:   1,649,215
#   Outbound Tokens:         51,550
#   Total Tokens:            2,036,910
#   Financial Cost ($USD):   $1.0145
#   Wall Clock Duration:     346.74s
#   Step Latencies (s):      []
#   Role Execution Rounds:   lib: 1, pretense:implementation: 1, pretense:interface: 1, pretense_coverage: 1, pretense_qa: 2, pretense_spec_qa: 2 (Total: 8)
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
from pretense import PretenseSpecificationError, test_only


class BufferError(PretenseSpecificationError):
    """Base exception for all ring buffer operations."""


class BufferEmptyError(BufferError):
    """Raised when attempting to pop or read from an empty ring buffer."""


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

    def push(self, item: Any) -> Optional[Any]:
        """Appends an item to the circular buffer with overwrite eviction on saturation.

        Args:
            item: Item to store into the buffer.

        Returns:
            The evicted oldest item if the buffer was full, or None if space was available.
        """
        ...

    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer.

        Returns:
            The oldest item stored in the buffer.

        Raises:
            BufferEmptyError: If the circular buffer contains zero items.
        """
        ...

    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        ...

    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:41:16Z
# LAST_CHANGED: 2026-11-19T22:43:00Z
# CHANGES:
# - [2026-11-19T22:43:00Z] [kind:new] [Lines: 1-2, 5-6, 8-59] [Scope: BufferError,BufferEmptyError,RingBuffer] Delta: Implement BufferError, BufferEmptyError, and RingBuffer protocol with capacity, size, push, pop, clear, and snapshot_items | Why: Initial interface realization matching low/ring_buffer.pyi
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Concrete realization of bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional
from pretense import test_only
from support.lib.lifecycle import singleton
from . import ring_buffer
from .ring_buffer import BufferEmptyError


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of bounded circular FIFO buffer with default capacity 10."""

    tier: str = "system"

    def __init__(self) -> None:
        self._capacity: int = 10
        self._buffer: List[Any] = [None] * self._capacity
        self._head: int = 0
        self._size: int = 0

    @property
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        return self._capacity

    @property
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        return self._size

    def push(self, item: Any) -> Optional[Any]:
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        if self._size == self._capacity:
            # Buffer is saturated: evict oldest item at head and advance head.
            evicted = self._buffer[self._head]
            self._buffer[self._head] = item
            self._head = (self._head + 1) % self._capacity
            return evicted
        # Space is available: write item at tail position and increment size.
        tail = (self._head + self._size) % self._capacity
        self._buffer[tail] = item
        self._size += 1
        return None

    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        if self._size == 0:
            raise BufferEmptyError("Cannot pop from an empty ring buffer.")
        item = self._buffer[self._head]
        self._buffer[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        self._buffer = [None] * self._capacity
        self._head = 0
        self._size = 0

    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        return [
            self._buffer[(self._head + offset) % self._capacity]
            for offset in range(self._size)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:46:12Z
# LAST_CHANGED: 2026-11-19T22:43:09Z
# CHANGES:
# - [2026-11-19T22:43:09Z] [kind:new] [Lines: 1-2, 5-9, 11-70] [Scope: RingBuffer] Delta: Implement circular RingBuffer singleton with capacity 10, push overwrite eviction, pop with BufferEmptyError, clear, and snapshot_items | Why: Initial concrete realization matching low/ring_buffer_impl.pyi
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:46:12Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:45:47Z
# --- END AUTOFAB METADATA ---

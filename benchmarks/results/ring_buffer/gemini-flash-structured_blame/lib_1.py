# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_224020_gemini-flash_ring_buffer
# Timestamp: 2026-11-19T22:40:20.215811+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 214,381
#   Cached Inbound Tokens:   998,496
#   Outbound Tokens:         31,746
#   Total Tokens:            1,244,623
#   Financial Cost ($USD):   $0.6346
#   Wall Clock Duration:     272.63s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 2, lib: 1, qa: 2, test: 1, test_spec_qa: 1 (Total: 7)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       9
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: ring_buffer.py ===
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
# LAST_CLEANED: 2026-11-19T22:41:08Z
# LAST_CHANGED: 2026-11-19T22:42:39Z
# CHANGES:
# - [2026-11-19T22:42:39Z] [kind:new] [Lines: 3, 5-50] [Scope: BufferError,BufferEmptyError,RingBuffer] Delta: Implement BufferError, BufferEmptyError, and RingBuffer protocol with capacity, size, push, pop, clear, and snapshot_items | Why: Initialize library interface module matching low/ring_buffer.pyi specification
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
from __future__ import annotations

from typing import Any, List, Optional

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import singleton

from . import ring_buffer
from .ring_buffer import BufferEmptyError


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of bounded circular FIFO buffer."""

    tier: str = "system"

    def __init__(self) -> None:
        # Initialize empty fixed-capacity circular array storage.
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
        if self._size < self._capacity:
            # Store item at the next free tail slot and grow active count.
            tail = (self._head + self._size) % self._capacity
            self._buffer[tail] = item
            self._size += 1
            return None
        # Evict the oldest item at head, overwrite in place, and advance head.
        evicted = self._buffer[self._head]
        self._buffer[self._head] = item
        self._head = (self._head + 1) % self._capacity
        return evicted

    @operation
    @override
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        if self._size == 0:
            raise BufferEmptyError("Cannot pop from an empty ring buffer.")
        # Read oldest item at head, clear slot, advance head, and shrink count.
        item = self._buffer[self._head]
        self._buffer[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    @operation
    @override
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        # Reset backing slots and indices to restore the empty state.
        self._buffer = [None] * self._capacity
        self._head = 0
        self._size = 0

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        # Gather active elements from head in arrival order without mutating state.
        return [
            self._buffer[(self._head + offset) % self._capacity]
            for offset in range(self._size)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:44:48Z
# LAST_CHANGED: 2026-11-19T22:42:48Z
# CHANGES:
# - [2026-11-19T22:42:48Z] [kind:new] [Lines: 3, 5-84] [Scope: RingBuffer] Delta: Implement @singleton RingBuffer with capacity 10, circular FIFO array, overwrite eviction on push, BufferEmptyError on empty pop, clear, and snapshot_items | Why: Initialize concrete ring buffer singleton matching low/ring_buffer_impl.pyi
# COVERAGE_AUDIT: 2026-11-19T22:44:48Z
# QA_AUDIT: 2026-11-19T22:44:22Z
# --- END AUTOFAB METADATA ---

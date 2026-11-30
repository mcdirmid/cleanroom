# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_224039_gemini-flash_ring_buffer_pretense
# Timestamp: 2026-11-19T22:40:39.904741+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 463,634
#   Cached Inbound Tokens:   3,530,100
#   Outbound Tokens:         91,372
#   Total Tokens:            4,085,106
#   Financial Cost ($USD):   $1.6455
#   Wall Clock Duration:     654.44s
#   Step Latencies (s):      []
#   Role Execution Rounds:   edge_cases: 1, lib: 1, pretense:implementation: 3, pretense:interface: 2, pretense_coverage: 2, pretense_qa: 1, pretense_spec_qa: 3 (Total: 13)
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
"""Interface definitions and error types for bounded circular ring buffer."""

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
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        ...

    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        ...

    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        ...

    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:42:29Z
# LAST_CHANGED: 2026-11-19T22:44:24Z
# CHANGES:
# - [2026-11-19T22:44:24Z] [kind:new] [Lines: 1-2, 5-6, 8-45] [Scope: BufferError,BufferEmptyError,RingBuffer] Delta: Implement BufferError, BufferEmptyError, and RingBuffer protocol with snapshot_items | Why: Realize low/ring_buffer.pyi interface definitions and error hierarchy
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
"""Concrete implementation of bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional
from pretense import test_only
from support.lib.lifecycle import singleton
from . import ring_buffer


@singleton
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of bounded circular FIFO buffer with default capacity 10."""

    tier: str = "system"

    def __init__(self) -> None:
        # Initialize empty fixed-capacity circular buffer state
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
        """Appends an item to the circular buffer, evicting the oldest item if full."""
        if self._size < self._capacity:
            # Store item at next available circular slot when capacity remains
            write_index = (self._head + self._size) % self._capacity
            self._buffer[write_index] = item
            self._size += 1
            return None
        # Overwrite oldest entry at head and advance head when buffer is saturated
        evicted = self._buffer[self._head]
        self._buffer[self._head] = item
        self._head = (self._head + 1) % self._capacity
        return evicted

    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        if self._size == 0:
            # Reject pop attempts on an empty buffer
            raise ring_buffer.BufferEmptyError("Cannot pop from an empty ring buffer.")
        # Remove oldest entry at head, clear slot reference, and advance head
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
# LAST_CLEANED: 2026-11-19T22:51:26Z
# LAST_CHANGED: 2026-11-19T22:44:31Z
# CHANGES:
# - [2026-11-19T22:44:31Z] [kind:new] [Lines: 1-2, 5-8, 10-72] [Scope: RingBuffer] Delta: Implement bounded circular RingBuffer singleton with push, pop, clear, and snapshot_items | Why: Realize low/ring_buffer_impl.pyi system singleton with capacity 10 and FIFO eviction
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:51:26Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:50:59Z
# --- END AUTOFAB METADATA ---

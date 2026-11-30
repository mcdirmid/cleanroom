# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_224026_gemini-flash_ring_buffer
# Timestamp: 2026-11-19T22:40:26.309218+00:00
# Benchmark Task: ring_buffer
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 302,324
#   Cached Inbound Tokens:   1,618,315
#   Outbound Tokens:         45,936
#   Total Tokens:            1,966,575
#   Financial Cost ($USD):   $0.9194
#   Wall Clock Duration:     563.06s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 1, edge_cases: 2, lib: 1, qa: 2, test: 1, test_spec_qa: 2 (Total: 9)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       11
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: ring_buffer.py ===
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
# LAST_CLEANED: 2026-11-19T22:42:30Z
# LAST_CHANGED: 2026-11-19T22:44:17Z
# CHANGES:
# - [2026-11-19T22:44:17Z] [kind:new] [Lines: 3-4, 6-43] [Scope: BufferError,BufferEmptyError,RingBuffer] Delta: Implement BufferError, BufferEmptyError, and RingBuffer protocol with snapshot_items | Why: Realize low-level ring_buffer interface specification
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_impl.py ===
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
        # Initialize empty fixed-capacity circular storage with default capacity 10.
        self._capacity: int = 10
        self._buffer: List[Any] = [None] * self._capacity
        self._head: int = 0
        self._size: int = 0

    @property
    def capacity(self) -> int:
        # Return maximum number of items permitted in the buffer.
        return self._capacity

    @property
    def size(self) -> int:
        # Return current number of items stored in the buffer.
        return self._size

    def push(self, item: Any) -> Optional[Any]:
        if self._size < self._capacity:
            # Store item at next available circular slot and advance size.
            tail = (self._head + self._size) % self._capacity
            self._buffer[tail] = item
            self._size += 1
            return None

        # Buffer is saturated: evict oldest item at head, overwrite in place, and advance head.
        evicted = self._buffer[self._head]
        self._buffer[self._head] = item
        self._head = (self._head + 1) % self._capacity
        return evicted

    def pop(self) -> Any:
        if self._size == 0:
            # Reject pop when buffer contains zero items.
            raise ring_buffer.BufferEmptyError("Cannot pop from an empty ring buffer.")

        # Remove and return oldest item at head, advancing head and decrementing size.
        item = self._buffer[self._head]
        self._buffer[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    def clear(self) -> None:
        # Reset circular storage slots, head index, and item count to empty state.
        self._buffer = [None] * self._capacity
        self._head = 0
        self._size = 0

    @test_only
    def snapshot_items(self) -> List[Any]:
        # Build a fresh list of active items in FIFO order without mutating buffer state.
        return [
            self._buffer[(self._head + offset) % self._capacity]
            for offset in range(self._size)
        ]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:49:46Z
# LAST_CHANGED: 2026-11-19T22:44:25Z
# CHANGES:
# - [2026-11-19T22:44:25Z] [kind:new] [Lines: 3-6, 8-70] [Scope: RingBuffer] Delta: Implement RingBuffer singleton with circular storage, push eviction, pop, clear, and snapshot_items | Why: Realize low-level ring_buffer_impl bounded FIFO buffer contracts
# COVERAGE_AUDIT: 2026-11-19T22:49:46Z
# QA_AUDIT: 2026-11-19T22:48:58Z
# --- END AUTOFAB METADATA ---

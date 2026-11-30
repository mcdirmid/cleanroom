"""Low-level implementation specification for bounded circular ring buffer."""

from __future__ import annotations

from typing import Any, List, Optional
from support.lib.framework import operation, override, singleton_type
from pretense import test_only
import ring_buffer


@singleton_type("system")
class RingBuffer(ring_buffer.RingBuffer):
    """Concrete realization of bounded circular FIFO buffer.

    GROUNDING:
    - Realizes a bounded FIFO sequence initialized empty with default capacity 10.
    """

    tier: str = "system"

    @property
    @override
    def capacity(self) -> int:
        """Maximum number of items permitted in the circular buffer."""
        ...

    @property
    @override
    def size(self) -> int:
        """Current number of items stored in the circular buffer."""
        ...

    @operation
    @override
    def push(self, item: Any) -> Optional[Any]:
        """Appends an item to the circular buffer with overwrite eviction on saturation."""
        ...

    @operation
    @override
    def pop(self) -> Any:
        """Removes and returns the oldest item from the circular buffer."""
        ...

    @operation
    @override
    def clear(self) -> None:
        """Removes all items from the circular buffer, resetting size to zero."""
        ...

    @operation
    @override
    @test_only
    def snapshot_items(self) -> List[Any]:
        """Returns non-destructive snapshot of active items in circular FIFO arrival order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-10T07:51:09Z
# LAST_CHANGED: 2026-11-02T19:50:00Z
# CHANGE: Implement snapshot_items @test_only query in RingBuffer
# CODE_HASH: 300e9477b3fa
# SPEC_QA_AUDIT: 2026-11-10T07:51:09Z
# --- END AUTOFAB METADATA ---

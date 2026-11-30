"""Low-level implementation specification for consolidated stream buffer."""

from __future__ import annotations

from typing import Optional
from support.lib.framework import operation, override, singleton_type
import stream_reader
import stream_writer


@singleton_type("system")
class StreamBuffer(stream_reader.StreamReader, stream_writer.StreamWriter):
    """Concrete realization of stream buffer implementing both reader and writer protocols.

    GROUNDING:
    - Realizes a unified in-memory FIFO payload sequence initialized empty with cumulative written count 0.
    """

    tier: str = "system"

    @property
    @override
    def unread_count(self) -> int:
        """Current number of unread payloads remaining in the buffer."""
        ...

    @property
    @override
    def has_data(self) -> bool:
        """Indicates whether unread payloads remain available in the buffer."""
        ...

    @property
    @override
    def written_count(self) -> int:
        """Cumulative count of payloads written to the buffer."""
        ...

    @operation
    @override
    def read(self) -> Optional[str]:
        """Reads and extracts the oldest unread payload from the buffer.

        Returns:
            Oldest unread payload string, or None if buffer is empty.
        """
        ...

    @operation
    @override
    def write(self, payload: str) -> None:
        """Writes a string payload to the buffer.

        Args:
            payload: Non-empty string payload to write.

        Raises:
            stream_writer.PayloadEmptyError: If payload is empty.
        """
        ...

    @operation
    @override
    def clear(self) -> None:
        """Purges all buffered payloads and resets written count to zero."""
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-11-03T23:55:00Z
# LAST_CHANGED: 2026-11-03T23:55:00Z
# CHANGE: Initial creation of multi_interface_impl low-level specification
# SPEC_QA_AUDIT: 2026-11-03T23:55:00Z
# --- END CLEANROOM METADATA ---

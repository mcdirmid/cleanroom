# Concrete scenarios for audit_journal interface

1. **Append, idempotency, and ordered read**: Appending `e1` (`SAGA_STARTED`) and `e2` (`STEP_COMPLETED`) for `s1` assigns `seq=1` and `seq=2`. Re-appending `e2` returns the exact `seq=2` event without increasing `event_count("s1")`. `read_saga_events("s1")` returns `(e1, e2)` in ascending `seq` order.
2. **Terminal sealing**: Calling `mark_terminal("s1", "e3", "completed")` sets `is_terminal("s1")` to `True`. Re-calling `mark_terminal("s1", "e3", "completed")` returns the existing event, whereas appending a new `e4` raises `TerminalSagaError`.
3. **Operational I/O rollback**: When `is_writable()` is `False`, calling `append_event`, `read_saga_events`, or `mark_terminal` raises `JournalIOException` and leaves `event_count("s1")` and `is_terminal("s1")` unchanged.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
-->

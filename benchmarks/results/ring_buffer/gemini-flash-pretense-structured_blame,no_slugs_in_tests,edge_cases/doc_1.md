# Edge cases for ring_buffer

- Pushing onto an empty buffer (`size == 0`) or into the final free slot (`size == capacity - 1`) stores the item—including `None`—increments `size` by 1, and returns `None` (`[slug:ring_buffer.push.available_capacity]`). [slug:edge.ring_buffer.push_available_and_none_item]
- On a capacity-1 buffer (`capacity == 1`) at saturation (`size == 1`), `push()` evicts and returns the sole stored item (returning `None` when the evicted item was `None`) while storing the new item—including `None`—and keeping `size == 1` (`[slug:ring_buffer.push.overwrite_eviction]`). [slug:edge.ring_buffer.push_capacity_one_and_none_eviction]
- After interleaved `push()` and `pop()` calls advance and wrap the circular buffer around capacity boundaries, pushing when `size == capacity` evicts the oldest remaining item in FIFO order and preserves `size == capacity` (`[slug:ring_buffer.push.overwrite_eviction]`, `[slug:ring_buffer.pop.non_empty]`). [slug:edge.ring_buffer.push_wrap_around_overwrite_fifo]
- Calling `pop()` when `size == 0`—on an initially empty buffer, a buffer drained to zero via `pop()`, or a buffer emptied via `clear()`—raises `BufferEmptyError` (`[slug:ring_buffer.pop.empty_buffer]`). [slug:edge.ring_buffer.pop_empty_initial_drained_cleared]
- Calling `pop()` on a non-empty buffer containing `None`, duplicate items, or wrapped/overwritten entries removes and returns the oldest item in FIFO order and decrements `size` by 1 down to `0` (`[slug:ring_buffer.pop.non_empty]`). [slug:edge.ring_buffer.pop_non_empty_wrapped_and_none]
- Calling `clear()` on either an empty buffer (`size == 0`) or a full/wrapped buffer (`size == capacity`) removes all items, resets `size` to `0`, and preserves `capacity` so subsequent pushes start fresh (`[slug:ring_buffer.clear.reset_size]`). [slug:edge.ring_buffer.clear_empty_and_full_preserves_capacity]
- Calling `snapshot_items()` on an empty buffer (`size == 0`) returns `[]`, and on a wrapped or overwritten buffer returns items in FIFO arrival order without mutating `size` or buffer contents (`[slug:ring_buffer.snapshot_items.fifo_order]`). [slug:edge.ring_buffer.snapshot_empty_and_wrapped_fifo]
- Mutating the list returned by `snapshot_items()` has no effect on subsequent `snapshot_items()` or `pop()` calls because each call returns a fresh list (`[slug:ring_buffer.snapshot_items.fifo_order]`). [slug:edge.ring_buffer.snapshot_fresh_list_isolation]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T22:48:47Z
LAST_CHANGED: 2026-11-19T22:47:15Z
CHANGES:
- [2026-11-19T22:40:28Z] [kind:legacy] Delta: new file
- [2026-11-19T22:47:15Z] [kind:new] [Lines: 8-18] Delta: Document edge cases for RingBuffer push/pop/clear/snapshot_items with canonical slugs | Why: Resolve pretense_spec_qa feedback covering empty pop, capacity-1/None eviction, wrap-around FIFO, clear, and snapshot isolation
PRE_REQ_AUDIT: 2026-11-19T22:48:47Z
-->

<!-- File: ring_buffer.md -->
# Edge cases for ring_buffer

- Pushing into a freshly initialized empty buffer (size 0, capacity 10) stores the item, increments size to 1, and returns None under `[slug:ring_buffer.push.available_capacity]` [slug:edge.ring_buffer.push_into_empty]
- Filling the last free slot (size equals capacity minus 1) must return None and leave size equal to capacity with no eviction under `[slug:ring_buffer.push.available_capacity]` [slug:edge.ring_buffer.push_fills_last_slot]
- Pushing a single item when size equals capacity evicts exactly the oldest item, keeps size at capacity, and returns that evicted item under `[slug:ring_buffer.push.overwrite_eviction]` [slug:edge.ring_buffer.push_full_evicts_one]
- Repeated pushes at saturation must evict items in FIFO arrival order, never the most recently pushed item, preserving size at capacity under `[slug:ring_buffer.push.overwrite_eviction]` [slug:edge.ring_buffer.saturated_eviction_order]
- Pushing the value None into a buffer with free space is a stored item that returns None, so the None result is not a reliable eviction signal under `[slug:ring_buffer.push.available_capacity]` [slug:edge.ring_buffer.push_none_item_ambiguity]
- Popping from a buffer with size zero MUST raise BufferEmptyError and must not change size or stored items (atomic failure) under `[slug:ring_buffer.pop.empty_buffer]` [slug:edge.ring_buffer.pop_empty_raises]
- Popping the sole stored item decrements size to zero and returns that item, and the immediately following pop raises BufferEmptyError under `[slug:ring_buffer.pop.non_empty]` [slug:edge.ring_buffer.pop_to_empty]
- Stored duplicate or equal-but-distinct objects are popped and evicted in arrival order, with the oldest occurrence removed first under `[slug:ring_buffer.pop.non_empty]` and `[slug:ring_buffer.push.overwrite_eviction]` [slug:edge.ring_buffer.duplicate_items_order]
- Calling clear on an already empty buffer leaves size at zero, raises no exception, and a later pop still raises BufferEmptyError under `[slug:ring_buffer.clear.reset_size]` [slug:edge.ring_buffer.clear_empty_noop]
- Calling clear after saturation removes all items, resets size to zero, and subsequent pushes start from an empty buffer without eviction under `[slug:ring_buffer.clear.reset_size]` [slug:edge.ring_buffer.clear_after_saturation]
- Calling snapshot_items on an empty buffer returns a fresh empty list (not a shared or internal reference) with size still zero under `[slug:ring_buffer.snapshot_items.fifo_order]` [slug:edge.ring_buffer.snapshot_empty_fresh_list]
- snapshot_items after wrap-around eviction returns exactly the currently active items in FIFO arrival order, excluding every evicted item, under `[slug:ring_buffer.snapshot_items.fifo_order]` [slug:edge.ring_buffer.snapshot_after_wraparound]
- Repeated snapshot_items calls without intervening mutation return equal sequences, and mutating the returned list must not alter buffer contents or size under `[slug:ring_buffer.snapshot_items.fifo_order]` [slug:edge.ring_buffer.snapshot_non_destructive]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T19:31:03Z
LAST_CHANGED: 2026-11-20T19:31:54Z
CHANGES:
- [2026-11-20T19:31:54Z] [kind:new] [Lines: 1-15] [Scope: push,pop,clear,snapshot_items,BufferEmptyError] Delta: Author edge-case spec covering push/pop/clear/snapshot boundaries, saturation eviction, empty pop, and snapshot freshness | Why: Enumerates contracted ring buffer boundary and failure behaviors with unique edge slugs
-->


<!-- File: ring_buffer_impl.md -->
# Edge cases for ring_buffer_impl

- A freshly realized RingBuffer has size zero and the documented default capacity of 10, so capacity minus 1 pushes all return None without eviction [slug:edge.ring_buffer_impl.fresh_default_capacity]
- Two references to the system-tier RingBuffer singleton observe the same state, so a push through one reference is visible via size, pop, and snapshot_items through the other [slug:edge.ring_buffer_impl.singleton_shared_state]
- Pushing at size equal to capacity returns the evicted oldest item, leaves size exactly at capacity, and makes the new item the most recent arrival under `[slug:ring_buffer.push.overwrite_eviction]` [slug:edge.ring_buffer_impl.full_push_keeps_size]
- After the buffer saturates and wraps, pop returns the oldest surviving item (the first item after the last evicted one), not the newest under `[slug:ring_buffer.pop.non_empty]` [slug:edge.ring_buffer_impl.pop_after_wraparound]
- Pop on an empty realized buffer raises BufferEmptyError, which is also catchable as the base BufferError, and state remains size zero under `[slug:ring_buffer.pop.empty_buffer]` [slug:edge.ring_buffer_impl.pop_empty_error_hierarchy]
- Clearing a saturated buffer then refilling it to capacity must not evict anything until a push occurs at full size, confirming the read/write cursors were reset by `[slug:ring_buffer.clear.reset_size]` [slug:edge.ring_buffer_impl.clear_then_refill]
- snapshot_items on the realized buffer returns a fresh list in FIFO arrival order over wrapped memory, and does not advance or reset the internal cursors under `[slug:ring_buffer.snapshot_items.fifo_order]` [slug:edge.ring_buffer_impl.snapshot_preserves_cursors]
- Storing None and other non-trivial item shapes (mutable objects, equal-but-distinct instances) preserves arrival order and identity through push, pop, and snapshot_items under `[slug:ring_buffer.snapshot_items.fifo_order]` [slug:edge.ring_buffer_impl.heterogeneous_items_order]
- An empty-buffer pop failure leaves both size and the full snapshot unchanged, so a failed pop is an atomic no-op under `[slug:ring_buffer.pop.empty_buffer]` [slug:edge.ring_buffer_impl.failed_pop_atomic]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T19:38:44Z
LAST_CHANGED: 2026-11-20T19:31:58Z
CHANGES:
- [2026-11-20T19:31:58Z] [kind:new] [Lines: 1-11] [Scope: RingBuffer,capacity,size,push,pop,clear,snapshot_items] Delta: Author implementation edge-case spec covering default capacity, singleton state, wrap-around order, cursor reset, and atomic empty pop | Why: Documents concrete realization boundary behaviors matching the low-level contract
CROSS_QA_AUDIT: 2026-11-20T19:38:44Z
TEST_REQ_AUDIT: 2026-11-20T19:38:14Z
-->

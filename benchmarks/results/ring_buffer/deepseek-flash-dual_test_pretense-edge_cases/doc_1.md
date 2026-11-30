<!-- File: ring_buffer.md -->
# Edge cases for ring_buffer

- Zero-capacity buffer (abstract/fake state-machine boundary only): the concrete `RingBuffer` is constructed with its fixed default capacity of 10 and no explicit-capacity concrete construction (for example capacity 0 or 3) is contracted, so a capacity-0 buffer is only observable through the abstract state machine; there `size` stays 0 and `push` observes `size == capacity` with no oldest item to return [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.zero_capacity].
- Empty buffer `pop` with `size == 0` must raise `BufferEmptyError` rather than returning a sentinel or raising a bare `BufferError` [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.pop_empty].
- Failed `pop` on an empty buffer is atomic: it leaves `size` at 0 and the contents reported by `snapshot_items` unchanged [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.pop_empty_atomic].
- Push at the fill boundary: when `size == capacity - 1`, `push` stores the item, returns `None`, and increments `size` to exactly `capacity` [slug:ring_buffer.push.available_capacity] [slug:edge.ring_buffer.push_fill_boundary].
- Push at saturation: when `size == capacity`, `push` evicts exactly one oldest item, returns that evicted item, and keeps `size` unchanged at `capacity` [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.push_saturated].
- Storing `None` obscures eviction detection: `push(None)` returns `None` both when space was available and when a stored `None` was evicted, so eviction must be confirmed through `size`/`snapshot_items` rather than the return value [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.push_none_ambiguity].
- Repeated eviction wraparound: pushing more than `capacity` distinct items retains exactly the most recent `capacity` items in arrival order, discarding the oldest first [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.eviction_wraparound].
- Duplicate-value eviction: with repeated equal items, eviction removes the earliest arrival of that value and preserves the remaining multiset in arrival order, not by value identity [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.eviction_duplicates].
- Interleaved push/pop at capacity: alternating a `push` on a full buffer with a `pop` leaves `size` at `capacity - 1` and preserves FIFO order of the surviving items across the wraparound index [slug:ring_buffer.push.overwrite_eviction] [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer.interleaved_wrap].
- `clear` on an already-empty buffer is idempotent: it succeeds without raising and keeps `size == 0` [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer.clear_empty].
- `clear` on a saturated buffer drops all items, so a subsequent `pop` raises `BufferEmptyError` and `snapshot_items` returns `[]` [slug:ring_buffer.clear.reset_size] [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.clear_saturated].
- `snapshot_items` on an empty buffer returns a fresh empty list, never `None` and never a shared mutable singleton [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_empty].
- `snapshot_items` must be non-destructive: repeated calls return equal lists and never change `size` or the outcome of a following `pop` [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_nondestructive].
- Returned snapshot list is independent: mutating the list returned by `snapshot_items` does not alter buffer contents or later snapshot results [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_aliasing].
- Snapshot order after wraparound: after evictions, `snapshot_items` still reports items oldest-to-newest by arrival, not by physical storage index [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_after_wrap].
- Size invariants hold after every operation: `size` never exceeds `capacity`, never drops below zero, and `capacity` itself never changes across `push`/`pop`/`clear` [slug:ring_buffer.push.available_capacity] [slug:ring_buffer.pop.non_empty] [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer.size_invariants].
- Full drain to empty: popping exactly `size` items returns them in FIFO order and ends with `size == 0`, and the next `pop` raises `BufferEmptyError` [slug:ring_buffer.pop.non_empty] [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.full_drain].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T20:36:02Z
LAST_CHANGED: 2026-11-20T20:36:25Z
CHANGES:
- [2026-11-20T20:21:33Z] [kind:new] [Lines: 1-2, 4-19] Delta: Author edge-case spec for RingBuffer covering zero capacity, empty/full push-pop boundaries, None ambiguity, wraparound eviction, clear idempotence, snapshot freshness and non-destructiveness | Why: Enumerate contracted boundary, topology, and snapshot invariants required for test coverage
- [2026-11-20T20:36:25Z] [kind:fix] [Lines: 3] Delta: Scope zero-capacity bullet to abstract/fake state-machine boundary; note concrete RingBuffer uses fixed default capacity 10 and explicit-capacity construction is not contracted | Why: Remove unrealizable concrete capacity-0 claim that implied an uncontracted explicit-capacity constructor
-->


<!-- File: ring_buffer_impl.md -->
# Edge cases for ring_buffer_impl

- Fresh construction: a new `RingBuffer` starts empty with `size == 0` and default `capacity` of 10, so `pop` fails with `BufferEmptyError` before any `push` [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer_impl.fresh_empty].
- Default-capacity saturation: the first 10 pushes fill the buffer, each returning `None` while `size` increments from 0 to 10, and no eviction occurs [slug:ring_buffer.push.available_capacity] [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer_impl.default_fill].
- Default-capacity wraparound: pushing an 11th item now that `size == capacity == 10` evicts the oldest item (the first pushed) and returns it, keeping `size == 10` and showing the retained window slides by one item per saturated push [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer_impl.default_wraparound].
- Singleton instance state: because the realization is a `@singleton_type("system")`, state mutated by `push`/`pop`/`clear` is visible to subsequent accesses of the same instance, so tests cannot assume a fresh empty buffer after prior operations [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer_impl.singleton_state].
- Empty snapshot on the concrete type: immediately after construction or after `clear`, `snapshot_items` returns `[]` rather than raising [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer_impl.snapshot_empty].
- `None` items on the concrete type: `push(None)` while not full returns `None`, and the stored `None` must still appear in `snapshot_items` and be returned by `pop` in FIFO position [slug:ring_buffer.push.available_capacity] [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer_impl.none_item].
- Evicting a stored `None` on a full buffer is observable only implicitly through unchanged `size` and the shifted snapshot, since the return value is indistinguishable from a no-space `None` [slug:ring_buffer.push.overwrite_eviction] [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer_impl.none_eviction].
- `clear` then reuse: after `clear`, `size` is 0 and `snapshot_items` is empty, and a subsequent `push` stores without eviction and returns `None` even if the buffer had been saturated before [slug:ring_buffer.clear.reset_size] [slug:ring_buffer.push.available_capacity] [slug:edge.ring_buffer_impl.clear_reuse].
- Repeated `snapshot_items` calls do not advance FIFO state or resize the buffer, so a `pop` after several snapshots returns the same oldest item [slug:ring_buffer.snapshot_items.fifo_order] [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer_impl.snapshot_then_pop].
- Full drain on the concrete type: popping all 10 items yields them in arrival order and ends at `size == 0`, after which `pop` raises `BufferEmptyError` and a further `push` starts at index zero without eviction [slug:ring_buffer.pop.non_empty] [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer_impl.full_drain].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T20:39:45Z
LAST_CHANGED: 2026-11-20T20:30:47Z
CHANGES:
- [2026-11-20T20:21:38Z] [kind:new] [Lines: 1-3, 6-12] Delta: Author edge-case spec for concrete RingBuffer covering default capacity 10 fill/wraparound, singleton state persistence, None storage/eviction, clear reuse and full drain | Why: Enumerate concrete realization boundary and stateful singleton edge cases required for test coverage
- [2026-11-20T20:30:47Z] [kind:fix] [Lines: 4-5] Delta: Fix off-by-one in default-capacity edge bullets: first 10 pushes fill without eviction returning None; 11th push evicts and returns the oldest item | Why: Align default capacity 10 edge spec with RingBuffer.push fill-boundary and saturation contracts
CROSS_QA_AUDIT: 2026-11-20T20:39:45Z
PRE_REQ_AUDIT: 2026-11-20T20:37:09Z
TEST_REQ_AUDIT: 2026-11-20T20:38:59Z
-->

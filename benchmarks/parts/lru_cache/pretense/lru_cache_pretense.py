"""Pretense interface state machine, fake, and fuzzing for lru_cache."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.lru_cache.lib.lru_cache import (
    CacheCapacityError,
    CacheKeyNotFoundError,
    LRUCache,
)


class LRUCacheStateMachine(StateMachine[Any]):
    """Stateless interface state machine for LRUCache."""

    def inner_capacity(self) -> int:
        ...

    def inner_size(self) -> int:
        ...

    def inner_keys_in_lru_order(self) -> List[str]:
        ...

    @transition(name="capacity")
    def capacity(self) -> int:
        ret = self.inner_capacity()
        assert ret > 0
        return ret

    @transition(name="size")
    def size(self) -> int:
        cap = self.inner_capacity()
        ret = self.inner_size()
        assert 0 <= ret <= cap
        return ret

    @transition(LRUCache.configure)
    def configure(self, capacity: int) -> None:
        valid(capacity, lambda: (1, 2, 4, 8))
        invalid(capacity, lambda: (0, -1, -5))
        require_arg(capacity > 0, error=CacheCapacityError)  # [slug:lru_cache.configure.invalid_capacity]
        before_keys = self.inner_keys_in_lru_order()
        self.inner_configure(capacity)
        after_cap = self.inner_capacity()
        after_keys = self.inner_keys_in_lru_order()
        assert after_cap == capacity  # [slug:lru_cache.configure.update_limit]
        if len(before_keys) > capacity:
            assert after_keys == before_keys[-capacity:]  # [slug:lru_cache.configure.downsize_eviction]

    def inner_configure(self, capacity: int) -> None:
        ...

    @transition(LRUCache.get)
    def get(self, key: str, default: Optional[Any]) -> Any:
        valid(key, lambda: ("k1", "k2", "k3", "missing"))
        valid(default, lambda: (None, "fallback", -1))
        before_keys = self.inner_keys_in_lru_order()
        ret = self.inner_get(key, default)
        after_keys = self.inner_keys_in_lru_order()
        if key in before_keys:
            assert after_keys[-1] == key  # [slug:lru_cache.get.hit]
        else:
            assert ret == default and after_keys == before_keys  # [slug:lru_cache.get.miss]
        return ret

    def inner_get(self, key: str, default: Optional[Any]) -> Any:
        ...

    @transition(LRUCache.put)
    def put(self, key: str, value: Any) -> Optional[Tuple[str, Any]]:
        valid(key, lambda: ("k1", "k2", "k3", "k4"))
        valid(value, lambda: (1, 2, "val"))
        cap = self.inner_capacity()
        before_keys = self.inner_keys_in_lru_order()
        ret = self.inner_put(key, value)
        after_keys = self.inner_keys_in_lru_order()
        if key in before_keys:
            assert ret is None and after_keys[-1] == key and len(after_keys) == len(before_keys)  # [slug:lru_cache.put.update_existing]
        elif len(before_keys) >= cap:
            assert ret is not None and ret[0] == before_keys[0] and after_keys[-1] == key  # [slug:lru_cache.put.evict_on_capacity]
        else:
            assert ret is None and after_keys[-1] == key and len(after_keys) == len(before_keys) + 1  # [slug:lru_cache.put.insert_below_capacity]
        return ret

    def inner_put(self, key: str, value: Any) -> Optional[Tuple[str, Any]]:
        ...

    @transition(LRUCache.peek)
    def peek(self, key: str, default: Optional[Any]) -> Any:
        valid(key, lambda: ("k1", "k2", "missing"))
        valid(default, lambda: (None, "fallback"))
        before_keys = self.inner_keys_in_lru_order()
        ret = self.inner_peek(key, default)
        after_keys = self.inner_keys_in_lru_order()
        if key in before_keys:
            assert after_keys == before_keys  # [slug:lru_cache.peek.present_key]
        else:
            assert ret == default and after_keys == before_keys  # [slug:lru_cache.peek.absent_key]
        return ret

    def inner_peek(self, key: str, default: Optional[Any]) -> Any:
        ...

    @transition(LRUCache.remove)
    def remove(self, key: str) -> Any:
        invalid(key, lambda: ("__missing_1__", "__missing_2__"))
        require_arg(key in self.inner_keys_in_lru_order(), error=CacheKeyNotFoundError)  # [slug:lru_cache.remove.key_not_found]
        before_sz = self.inner_size()
        ret = self.inner_remove(key)
        after_sz = self.inner_size()
        after_keys = self.inner_keys_in_lru_order()
        assert after_sz == before_sz - 1 and key not in after_keys  # [slug:lru_cache.remove.existing_key]
        return ret

    def inner_remove(self, key: str) -> Any:
        ...

    @transition(LRUCache.clear)
    def clear(self) -> None:
        self.inner_clear()
        sz = self.inner_size()
        keys = self.inner_keys_in_lru_order()
        assert sz == 0 and keys == []  # [slug:lru_cache.clear.reset_entries]

    def inner_clear(self) -> None:
        ...

    @transition(name="keys_in_lru_order")
    def keys_in_lru_order(self) -> List[str]:
        sz = self.inner_size()
        ret = self.inner_keys_in_lru_order()
        assert len(ret) == sz  # [slug:lru_cache.keys_in_lru_order.recency_order]
        return ret


@dataclass
class LRUCacheState:
    capacity: int = 3
    entries: List[Tuple[str, Any]] = field(default_factory=list)


class LRUCacheFakeStateMachine(LRUCacheStateMachine):
    """Stateful in-memory fake for LRUCache."""

    def make_initial_state(self) -> LRUCacheState:
        return LRUCacheState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.capacity = 3
        self.state.entries = [("k1", 1), ("k2", 2)]

    def inner_capacity(self) -> int:
        return self.state.capacity

    def inner_size(self) -> int:
        return len(self.state.entries)

    def inner_configure(self, capacity: int) -> None:
        self.state.capacity = capacity
        if len(self.state.entries) > capacity:
            self.state.entries = self.state.entries[-capacity:]

    def inner_get(self, key: str, default: Optional[Any]) -> Any:
        for i, (k, v) in enumerate(self.state.entries):
            if k == key:
                self.state.entries.pop(i)
                self.state.entries.append((k, v))
                return v
        return default

    def inner_put(self, key: str, value: Any) -> Optional[Tuple[str, Any]]:
        for i, (k, _) in enumerate(self.state.entries):
            if k == key:
                self.state.entries.pop(i)
                self.state.entries.append((key, value))
                return None
        evicted: Optional[Tuple[str, Any]] = None
        if len(self.state.entries) >= self.state.capacity:
            evicted = self.state.entries.pop(0)
        self.state.entries.append((key, value))
        return evicted

    def inner_peek(self, key: str, default: Optional[Any]) -> Any:
        for k, v in self.state.entries:
            if k == key:
                return v
        return default

    def inner_remove(self, key: str) -> Any:
        for i, (k, v) in enumerate(self.state.entries):
            if k == key:
                self.state.entries.pop(i)
                return v
        return None

    def inner_clear(self) -> None:
        self.state.entries.clear()

    def inner_keys_in_lru_order(self) -> List[str]:
        return [k for k, _ in self.state.entries]


FakeLRUCache = synthesize_fake(LRUCacheFakeStateMachine)


def make_lru_cache_fake(state: Optional[LRUCacheState] = None) -> Any:
    return FakeLRUCache(state=state)


FakeLRUCacheFuzzTest = compile_hypothesis_test_case(
    LRUCacheFakeStateMachine,
    name="FakeLRUCacheFuzzTest",
)

"""In-memory B+Tree storage engine with Write-Ahead Logging and recovery."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
from support.lib.lifecycle import singleton
from . import wal_btree


@dataclass
class _BPlusNode:
    is_leaf: bool
    keys: List[str] = field(default_factory=list)
    values: List[str] = field(default_factory=list)
    children: List[_BPlusNode] = field(default_factory=list)
    next_leaf: Optional[_BPlusNode] = None


@singleton
class BTreeStorageEngineImpl(wal_btree.BTreeStorageEngine):
    """Concrete B+Tree and Write-Ahead Log storage engine implementation."""

    tier = "system"

    def __init__(self) -> None:
        self._order: int = 4
        self._root: Optional[_BPlusNode] = None
        self._height: int = 0
        self._count: int = 0
        self._next_lsn: int = 1
        self._next_tx_id: int = 1
        self._wal: List[wal_btree.WalRecord] = []
        self._active_txs: Dict[int, List[Tuple[wal_btree.WalOpKind, str, Optional[str]]]] = {}
        self._checkpoint_lsn: int = 0
        self._checkpoint_data: Dict[str, str] = {}

    def _max_keys(self) -> int:
        return self._order - 1

    def _min_leaf_keys(self) -> int:
        return self._max_keys() // 2 or 1

    def _min_internal_keys(self) -> int:
        return (self._order + 1) // 2 - 1

    def _append_wal(
        self,
        tx_id: int,
        op: wal_btree.WalOpKind,
        key: Optional[str] = None,
        value: Optional[str] = None,
    ) -> int:
        lsn = self._next_lsn
        self._next_lsn += 1
        self._wal.append(
            wal_btree.WalRecord(lsn=lsn, tx_id=tx_id, op=op, key=key, value=value)
        )
        return lsn

    def _require_active_tx(self, tx_id: int) -> List[Tuple[wal_btree.WalOpKind, str, Optional[str]]]:
        buf = self._active_txs.get(tx_id)
        if buf is None:
            raise wal_btree.TransactionError(
                message=f"Transaction {tx_id} is not active.",
                tx_id=tx_id,
            )
        return buf

    def _find_leaf(self, key: str) -> Optional[_BPlusNode]:
        node = self._root
        while node is not None and not node.is_leaf:
            idx = bisect_right(node.keys, key)
            node = node.children[idx]
        return node

    def _tree_put(self, key: str, value: str) -> None:
        if self._root is None:
            self._root = _BPlusNode(is_leaf=True, keys=[key], values=[value])
            self._height = 1
            self._count = 1
            return
        split = self._insert_rec(self._root, key, value)
        if split is not None:
            sep_key, right_node = split
            self._root = _BPlusNode(
                is_leaf=False,
                keys=[sep_key],
                children=[self._root, right_node],
            )
            self._height += 1

    def _insert_rec(
        self, node: _BPlusNode, key: str, value: str
    ) -> Optional[Tuple[str, _BPlusNode]]:
        if node.is_leaf:
            idx = bisect_left(node.keys, key)
            if idx < len(node.keys) and node.keys[idx] == key:
                node.values[idx] = value
                return None
            node.keys.insert(idx, key)
            node.values.insert(idx, value)
            self._count += 1
            if len(node.keys) > self._max_keys():
                mid = len(node.keys) // 2
                right = _BPlusNode(
                    is_leaf=True,
                    keys=node.keys[mid:],
                    values=node.values[mid:],
                    next_leaf=node.next_leaf,
                )
                node.keys = node.keys[:mid]
                node.values = node.values[:mid]
                node.next_leaf = right
                return (right.keys[0], right)
            return None

        idx = bisect_right(node.keys, key)
        split = self._insert_rec(node.children[idx], key, value)
        if split is None:
            return None
        sep_key, right_child = split
        node.keys.insert(idx, sep_key)
        node.children.insert(idx + 1, right_child)
        if len(node.keys) > self._max_keys():
            mid = len(node.keys) // 2
            up_key = node.keys[mid]
            right = _BPlusNode(
                is_leaf=False,
                keys=node.keys[mid + 1 :],
                children=node.children[mid + 1 :],
            )
            node.keys = node.keys[:mid]
            node.children = node.children[: mid + 1]
            return (up_key, right)
        return None

    def _tree_delete(self, key: str) -> bool:
        if self._root is None:
            return False
        deleted = self._delete_rec(self._root, key)
        if not deleted:
            return False
        self._count -= 1
        if self._root.is_leaf:
            if not self._root.keys:
                self._root = None
                self._height = 0
        elif not self._root.keys:
            self._root = self._root.children[0]
            self._height -= 1
        return True

    def _delete_rec(self, node: _BPlusNode, key: str) -> bool:
        if node.is_leaf:
            idx = bisect_left(node.keys, key)
            if idx >= len(node.keys) or node.keys[idx] != key:
                return False
            node.keys.pop(idx)
            node.values.pop(idx)
            return True

        idx = bisect_right(node.keys, key)
        child = node.children[idx]
        if not self._delete_rec(child, key):
            return False

        min_req = self._min_leaf_keys() if child.is_leaf else self._min_internal_keys()
        if len(child.keys) >= min_req:
            return True

        # Try borrow from left sibling
        if idx > 0:
            left = node.children[idx - 1]
            left_min = self._min_leaf_keys() if left.is_leaf else self._min_internal_keys()
            if len(left.keys) > left_min:
                if child.is_leaf:
                    child.keys.insert(0, left.keys.pop())
                    child.values.insert(0, left.values.pop())
                    node.keys[idx - 1] = child.keys[0]
                else:
                    child.keys.insert(0, node.keys[idx - 1])
                    node.keys[idx - 1] = left.keys.pop()
                    child.children.insert(0, left.children.pop())
                return True

        # Try borrow from right sibling
        if idx + 1 < len(node.children):
            right = node.children[idx + 1]
            right_min = self._min_leaf_keys() if right.is_leaf else self._min_internal_keys()
            if len(right.keys) > right_min:
                if child.is_leaf:
                    child.keys.append(right.keys.pop(0))
                    child.values.append(right.values.pop(0))
                    node.keys[idx] = right.keys[0]
                else:
                    child.keys.append(node.keys[idx])
                    node.keys[idx] = right.keys.pop(0)
                    child.children.append(right.children.pop(0))
                return True

        # Merge with left or right sibling
        if idx > 0:
            left = node.children[idx - 1]
            if child.is_leaf:
                left.keys.extend(child.keys)
                left.values.extend(child.values)
                left.next_leaf = child.next_leaf
                node.keys.pop(idx - 1)
                node.children.pop(idx)
            else:
                left.keys.append(node.keys.pop(idx - 1))
                left.keys.extend(child.keys)
                left.children.extend(child.children)
                node.children.pop(idx)
        else:
            right = node.children[idx + 1]
            if child.is_leaf:
                child.keys.extend(right.keys)
                child.values.extend(right.values)
                child.next_leaf = right.next_leaf
                node.keys.pop(idx)
                node.children.pop(idx + 1)
            else:
                child.keys.append(node.keys.pop(idx))
                child.keys.extend(right.keys)
                child.children.extend(right.children)
                node.children.pop(idx + 1)
        return True

    def configure_order(self, order: int) -> None:
        if order < 3:
            raise wal_btree.InvalidOrderError(
                message=f"B+Tree order {order} must be >= 3.",
                order=order,
            )
        items = list(self.range_scan("", "\uffff")) if self._root is not None else []
        self._order = order
        self._root = None
        self._height = 0
        self._count = 0
        for k, v in items:
            self._tree_put(k, v)

    def get(self, key: str) -> Optional[str]:
        leaf = self._find_leaf(key)
        if leaf is None:
            return None
        idx = bisect_left(leaf.keys, key)
        if idx < len(leaf.keys) and leaf.keys[idx] == key:
            return leaf.values[idx]
        return None

    def put(self, key: str, value: str, tx_id: Optional[int] = None) -> None:
        if tx_id is None:
            self._append_wal(0, wal_btree.WalOpKind.PUT, key, value)
            self._tree_put(key, value)
            return
        buf = self._require_active_tx(tx_id)
        self._append_wal(tx_id, wal_btree.WalOpKind.PUT, key, value)
        buf.append((wal_btree.WalOpKind.PUT, key, value))

    def delete(self, key: str, tx_id: Optional[int] = None) -> bool:
        if tx_id is None:
            deleted = self._tree_delete(key)
            if deleted:
                self._append_wal(0, wal_btree.WalOpKind.DELETE, key, None)
            return deleted
        buf = self._require_active_tx(tx_id)
        existed = self.get(key) is not None
        for op, bk, _ in buf:
            if bk == key:
                existed = op == wal_btree.WalOpKind.PUT
        if existed:
            self._append_wal(tx_id, wal_btree.WalOpKind.DELETE, key, None)
            buf.append((wal_btree.WalOpKind.DELETE, key, None))
        return existed

    def range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        if start_key > end_key:
            raise wal_btree.InvalidRangeError(
                message=f"Invalid range [{start_key!r}, {end_key!r}].",
                start_key=start_key,
                end_key=end_key,
            )
        out: List[Tuple[str, str]] = []
        leaf = self._find_leaf(start_key)
        while leaf is not None:
            for k, v in zip(leaf.keys, leaf.values):
                if k > end_key:
                    return out
                if k >= start_key:
                    out.append((k, v))
            leaf = leaf.next_leaf
        return out

    def begin_tx(self) -> int:
        tx_id = self._next_tx_id
        self._next_tx_id += 1
        self._active_txs[tx_id] = []
        self._append_wal(tx_id, wal_btree.WalOpKind.BEGIN)
        return tx_id

    def commit_tx(self, tx_id: int) -> int:
        buf = self._require_active_tx(tx_id)
        for op, key, val in buf:
            if op == wal_btree.WalOpKind.PUT and val is not None:
                self._tree_put(key, val)
            elif op == wal_btree.WalOpKind.DELETE:
                self._tree_delete(key)
        del self._active_txs[tx_id]
        return self._append_wal(tx_id, wal_btree.WalOpKind.COMMIT)

    def abort_tx(self, tx_id: int) -> None:
        self._require_active_tx(tx_id)
        del self._active_txs[tx_id]
        self._append_wal(tx_id, wal_btree.WalOpKind.ABORT)

    def checkpoint(self) -> int:
        lsn = self._append_wal(0, wal_btree.WalOpKind.CHECKPOINT)
        self._checkpoint_lsn = lsn
        self._checkpoint_data = dict(self.range_scan("", "\uffff")) if self._root is not None else {}
        return lsn

    def simulate_crash(self) -> None:
        self._root = None
        self._height = 0
        self._count = 0
        self._active_txs.clear()

    def recover(self) -> int:
        self._root = None
        self._height = 0
        self._count = 0
        self._active_txs.clear()
        for k, v in self._checkpoint_data.items():
            self._tree_put(k, v)

        committed_txs = {
            r.tx_id
            for r in self._wal
            if r.op == wal_btree.WalOpKind.COMMIT
        }
        replayed = 0
        for rec in self._wal:
            if rec.lsn <= self._checkpoint_lsn:
                continue
            if rec.tx_id != 0 and rec.tx_id not in committed_txs:
                continue
            if rec.op == wal_btree.WalOpKind.PUT and rec.key is not None and rec.value is not None:
                self._tree_put(rec.key, rec.value)
                replayed += 1
            elif rec.op == wal_btree.WalOpKind.DELETE and rec.key is not None:
                self._tree_delete(rec.key)
                replayed += 1
        return replayed

    @property
    def tree_height(self) -> int:
        return self._height

    @property
    def key_count(self) -> int:
        return self._count

    def wal_records(self) -> Sequence[wal_btree.WalRecord]:
        return tuple(self._wal)

    def is_tree_balanced(self) -> bool:
        if self._root is None:
            return self._height == 0 and self._count == 0
        depths: List[int] = []

        def check(node: _BPlusNode, depth: int) -> bool:
            for i in range(len(node.keys) - 1):
                if node.keys[i] >= node.keys[i + 1]:
                    return False
            if node.is_leaf:
                depths.append(depth)
                return len(node.keys) == len(node.values)
            if len(node.children) != len(node.keys) + 1:
                return False
            return all(check(ch, depth + 1) for ch in node.children)

        ok = check(self._root, 1)
        return ok and len(set(depths)) == 1 and depths[0] == self._height

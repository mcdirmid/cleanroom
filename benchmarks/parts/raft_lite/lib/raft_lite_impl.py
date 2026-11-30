"""Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple
from support.lib.lifecycle import singleton
from . import raft_lite


@dataclass
class _NodeState:
    role: raft_lite.NodeRole = raft_lite.NodeRole.FOLLOWER
    current_term: int = 0
    voted_for: Optional[str] = None
    log: List[raft_lite.LogEntry] = field(default_factory=list)
    commit_index: int = 0
    last_applied: int = 0
    last_included_index: int = 0
    last_included_term: int = 0
    match_index: Dict[str, int] = field(default_factory=dict)


@singleton
class RaftClusterImpl(raft_lite.RaftCluster):
    """Deterministic single-process Raft-Lite consensus cluster with partition simulation."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: Dict[str, _NodeState] = {}
        self._partitions: Set[Tuple[str, str]] = set()

    @staticmethod
    def _pair(node_a: str, node_b: str) -> Tuple[str, str]:
        return (node_a, node_b) if node_a <= node_b else (node_b, node_a)

    def _require_node(self, node_id: str) -> _NodeState:
        state = self._nodes.get(node_id)
        if state is None:
            raise raft_lite.UnknownClusterNodeError(
                message=f"Unknown cluster node: {node_id}",
                node_id=node_id,
            )
        return state

    def _require_leader(self, node_id: str) -> _NodeState:
        state = self._require_node(node_id)
        if state.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {node_id} is not leader (role={state.role.value})",
                node_id=node_id,
                role=state.role,
            )
        return state

    @staticmethod
    def _last_log_index(state: _NodeState) -> int:
        if state.log:
            return state.log[-1].index
        return state.last_included_index

    @staticmethod
    def _last_log_term(state: _NodeState) -> int:
        if state.log:
            return state.log[-1].term
        return state.last_included_term

    @staticmethod
    def _term_at(state: _NodeState, index: int) -> Optional[int]:
        if index == 0:
            return 0
        if index == state.last_included_index:
            return state.last_included_term
        if index < state.last_included_index:
            return None
        offset = index - state.last_included_index - 1
        if 0 <= offset < len(state.log):
            return state.log[offset].term
        return None

    def register_node(self, node_id: str) -> None:
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                message=f"Duplicate cluster node: {node_id}",
                node_id=node_id,
            )
        self._nodes[node_id] = _NodeState()

    def partition(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        if node_a != node_b:
            self._partitions.add(self._pair(node_a, node_b))

    def heal(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(self._pair(node_a, node_b))

    def start_election(self, node_id: str) -> int:
        state = self._require_node(node_id)
        state.current_term += 1
        state.role = raft_lite.NodeRole.CANDIDATE
        state.voted_for = node_id
        election_term = state.current_term
        last_idx = self._last_log_index(state)
        last_term = self._last_log_term(state)

        votes = 1
        for peer in sorted(p for p in self._nodes if p != node_id):
            if self._pair(node_id, peer) not in self._partitions:
                res = self.handle_request_vote(
                    peer, election_term, node_id, last_idx, last_term
                )
                if res.term > state.current_term:
                    state.current_term = res.term
                    state.role = raft_lite.NodeRole.FOLLOWER
                    state.voted_for = None
                    return state.current_term
                if res.vote_granted:
                    votes += 1

        if (
            state.role == raft_lite.NodeRole.CANDIDATE
            and state.current_term == election_term
            and votes > len(self._nodes) // 2
        ):
            state.role = raft_lite.NodeRole.LEADER
            state.match_index = {p: 0 for p in self._nodes}
            state.match_index[node_id] = last_idx
        return state.current_term

    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> raft_lite.VoteResult:
        state = self._require_node(node_id)
        self._require_node(candidate_id)

        if term < state.current_term:
            return raft_lite.VoteResult(term=state.current_term, vote_granted=False)

        if term > state.current_term:
            state.current_term = term
            state.role = raft_lite.NodeRole.FOLLOWER
            state.voted_for = None

        own_last_term = self._last_log_term(state)
        own_last_index = self._last_log_index(state)
        up_to_date = (last_log_term > own_last_term) or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )
        can_vote = state.voted_for is None or state.voted_for == candidate_id
        if can_vote and up_to_date:
            state.voted_for = candidate_id
            return raft_lite.VoteResult(term=state.current_term, vote_granted=True)
        return raft_lite.VoteResult(term=state.current_term, vote_granted=False)

    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        state = self._require_leader(node_id)
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                message=f"Leader {node_id} lacks reachable majority quorum",
                node_id=node_id,
            )
        next_idx = self._last_log_index(state) + 1
        entry = raft_lite.LogEntry(
            term=state.current_term,
            index=next_idx,
            command=command,
        )
        state.log.append(entry)
        state.match_index[node_id] = next_idx
        return entry

    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[raft_lite.LogEntry],
        leader_commit: int,
    ) -> raft_lite.AppendResult:
        state = self._require_node(node_id)
        leader_state = self._require_node(leader_id)

        if term < state.current_term:
            return raft_lite.AppendResult(
                term=state.current_term, success=False, match_index=0
            )

        if term > state.current_term:
            state.current_term = term
            state.role = raft_lite.NodeRole.FOLLOWER
            state.voted_for = None
        elif state.role == raft_lite.NodeRole.CANDIDATE:
            state.role = raft_lite.NodeRole.FOLLOWER

        if prev_log_index > 0:
            if prev_log_index < state.last_included_index:
                return raft_lite.AppendResult(
                    term=state.current_term, success=False, match_index=0
                )
            matched_term = self._term_at(state, prev_log_index)
            if matched_term is None or matched_term != prev_log_term:
                return raft_lite.AppendResult(
                    term=state.current_term, success=False, match_index=0
                )

        for idx, new_entry in enumerate(entries):
            existing_term = self._term_at(state, new_entry.index)
            if existing_term is not None:
                if existing_term != new_entry.term:
                    cut = new_entry.index - state.last_included_index - 1
                    if cut >= 0:
                        del state.log[cut:]
                    state.log.extend(entries[idx:])
                    break
            else:
                state.log.extend(entries[idx:])
                break

        last_new_index = entries[-1].index if entries else prev_log_index
        if leader_commit > state.commit_index:
            state.commit_index = min(leader_commit, last_new_index)
            if state.commit_index > state.last_applied:
                state.last_applied = state.commit_index

        match_idx = self._last_log_index(state)
        if (
            leader_state.role == raft_lite.NodeRole.LEADER
            and leader_state.current_term == term
        ):
            leader_state.match_index[node_id] = match_idx

        return raft_lite.AppendResult(
            term=state.current_term,
            success=True,
            match_index=match_idx,
        )

    def advance_commit(self, node_id: str) -> int:
        state = self._require_leader(node_id)
        majority = len(self._nodes) // 2 + 1
        last_idx = self._last_log_index(state)
        for cand in range(last_idx, state.commit_index, -1):
            if self._term_at(state, cand) != state.current_term:
                continue
            replicated = sum(
                1 for p in self._nodes if state.match_index.get(p, 0) >= cand
            )
            if replicated >= majority:
                state.commit_index = cand
                if state.commit_index > state.last_applied:
                    state.last_applied = state.commit_index
                break
        return state.commit_index

    def compact_log(self, node_id: str, up_to_index: int) -> None:
        state = self._require_node(node_id)
        if up_to_index <= state.last_included_index or up_to_index > state.commit_index:
            raise raft_lite.InvalidCompactionError(
                message=(
                    f"Invalid compaction index {up_to_index} for node {node_id} "
                    f"(last_included={state.last_included_index}, commit={state.commit_index})"
                ),
                node_id=node_id,
                up_to_index=up_to_index,
            )
        compacted_term = self._term_at(state, up_to_index)
        if compacted_term is not None:
            state.last_included_term = compacted_term
        state.last_included_index = up_to_index
        state.log = [e for e in state.log if e.index > up_to_index]

    def node_ids(self) -> Sequence[str]:
        return tuple(sorted(self._nodes))

    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        return self._pair(node_a, node_b) in self._partitions

    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        return self._require_node(node_id).role

    def get_current_term(self, node_id: str) -> int:
        return self._require_node(node_id).current_term

    def get_voted_for(self, node_id: str) -> Optional[str]:
        return self._require_node(node_id).voted_for

    def get_commit_index(self, node_id: str) -> int:
        return self._require_node(node_id).commit_index

    def get_last_included_index(self, node_id: str) -> int:
        return self._require_node(node_id).last_included_index

    def get_last_included_term(self, node_id: str) -> int:
        return self._require_node(node_id).last_included_term

    def get_last_log_index(self, node_id: str) -> int:
        return self._last_log_index(self._require_node(node_id))

    def get_last_log_term(self, node_id: str) -> int:
        return self._last_log_term(self._require_node(node_id))

    def get_log_entry(self, node_id: str, index: int) -> Optional[raft_lite.LogEntry]:
        node = self._require_node(node_id)
        offset = index - node.last_included_index - 1
        if 0 <= offset < len(node.log):
            return node.log[offset]
        return None

    def has_quorum(self, node_id: str) -> bool:
        self._require_node(node_id)
        reachable = 1 + sum(
            1
            for peer in self._nodes
            if peer != node_id and self._pair(node_id, peer) not in self._partitions
        )
        return reachable > len(self._nodes) // 2

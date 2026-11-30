"""Pretense interface state machine, fake, and fuzzing for raft_lite."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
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
from benchmarks.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    DuplicateClusterNodeError,
    InvalidCompactionError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    RaftCluster,
    UnknownClusterNodeError,
    VoteResult,
)


class RaftClusterStateMachine(StateMachine[Any]):
    """Stateless interface state machine for RaftCluster."""

    def inner_node_ids(self) -> Sequence[str]:
        ...

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        ...

    def inner_get_role(self, node_id: str) -> NodeRole:
        ...

    def inner_get_current_term(self, node_id: str) -> int:
        ...

    def inner_get_commit_index(self, node_id: str) -> int:
        ...

    def inner_get_last_included_index(self, node_id: str) -> int:
        ...

    def inner_get_last_log_index(self, node_id: str) -> int:
        ...

    def inner_get_last_log_term(self, node_id: str) -> int:
        ...

    def inner_has_quorum(self, node_id: str) -> bool:
        ...

    def inner_register_node(self, node_id: str) -> None:
        ...

    def inner_partition(self, node_a: str, node_b: str) -> None:
        ...

    def inner_heal(self, node_a: str, node_b: str) -> None:
        ...

    def inner_start_election(self, node_id: str) -> int:
        ...

    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        ...

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        ...

    def inner_append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        ...

    def inner_advance_commit(self, node_id: str) -> int:
        ...

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        ...

    def _leader_nodes(self) -> Sequence[str]:
        return tuple(
            nid
            for nid in self.inner_node_ids()
            if self.inner_get_role(nid) == NodeRole.LEADER
        )

    @transition(RaftCluster.register_node)
    def register_node(self, node_id: str) -> None:
        known = tuple(self.inner_node_ids())
        valid(node_id, lambda: tuple(n for n in ("n1", "n2", "n3", "n4", "n5") if n not in known))
        invalid(node_id, lambda: known)
        require_arg(node_id not in known, error=DuplicateClusterNodeError)  # [slug:raft_lite.register.unique]
        self.inner_register_node(node_id)
        role = self.inner_get_role(node_id)
        term = self.inner_get_current_term(node_id)
        commit = self.inner_get_commit_index(node_id)
        last_idx = self.inner_get_last_log_index(node_id)
        assert role == NodeRole.FOLLOWER and term == 0 and commit == 0 and last_idx == 0  # [slug:raft_lite.register.initial_follower]

    @transition(RaftCluster.partition)
    def partition(self, node_a: str, node_b: str) -> None:
        known = tuple(self.inner_node_ids())
        valid(node_a, lambda: known)
        invalid(node_a, lambda: ("unknown_a",))
        valid(node_b, lambda: known)
        invalid(node_b, lambda: ("unknown_b",))
        require_arg(node_a in known, error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        require_arg(node_b in known, error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        self.inner_partition(node_a, node_b)
        ab = self.inner_is_partitioned(node_a, node_b)
        ba = self.inner_is_partitioned(node_b, node_a)
        assert ab and ba  # [slug:raft_lite.partition.symmetric_block]

    @transition(RaftCluster.heal)
    def heal(self, node_a: str, node_b: str) -> None:
        known = tuple(self.inner_node_ids())
        valid(node_a, lambda: known)
        invalid(node_a, lambda: ("unknown_a",))
        valid(node_b, lambda: known)
        invalid(node_b, lambda: ("unknown_b",))
        require_arg(node_a in known, error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        require_arg(node_b in known, error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        self.inner_heal(node_a, node_b)
        ab = self.inner_is_partitioned(node_a, node_b)
        ba = self.inner_is_partitioned(node_b, node_a)
        assert not ab and not ba  # [slug:raft_lite.heal.symmetric_clear]

    @transition(RaftCluster.start_election)
    def start_election(self, node_id: str) -> int:
        known = tuple(self.inner_node_ids())
        valid(node_id, lambda: known)
        invalid(node_id, lambda: ("unknown_node",))
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.election.known_node]
        before_term = self.inner_get_current_term(node_id)
        ret = self.inner_start_election(node_id)
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        assert ret == after_term and after_term >= before_term + 1  # [slug:raft_lite.election.increment_and_self_vote]
        assert after_role in (NodeRole.CANDIDATE, NodeRole.LEADER) and after_commit <= after_last_idx
        return ret

    @transition(RaftCluster.handle_request_vote)
    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        known = tuple(self.inner_node_ids())
        valid(node_id, lambda: known)
        invalid(node_id, lambda: ("unknown_node",))
        valid(term, lambda: (0, 1, 2, 3))
        valid(candidate_id, lambda: known)
        invalid(candidate_id, lambda: ("unknown_cand",))
        valid(last_log_index, lambda: (0, 1, 2))
        valid(last_log_term, lambda: (0, 1, 2))
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        require_arg(term >= 0)
        require_arg(candidate_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        require_arg(last_log_index >= 0)
        require_arg(last_log_term >= 0)

        before_term = self.inner_get_current_term(node_id)
        own_last_term = self.inner_get_last_log_term(node_id)
        own_last_idx = self.inner_get_last_log_index(node_id)

        ret = self.inner_handle_request_vote(
            node_id, term, candidate_id, last_log_index, last_log_term
        )
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)

        assert after_term >= before_term
        if term < before_term:
            assert (not ret.vote_granted) and ret.term == before_term  # [slug:raft_lite.vote.stale_term]
        else:
            if term > before_term:
                assert after_term == term and after_role == NodeRole.FOLLOWER  # [slug:raft_lite.vote.higher_term_step_down]
            up_to_date = (last_log_term > own_last_term) or (
                last_log_term == own_last_term and last_log_index >= own_last_idx
            )
            if ret.vote_granted:
                assert up_to_date  # [slug:raft_lite.vote.up_to_date_grant]
        return ret

    @transition(RaftCluster.propose)
    def propose(self, node_id: str, command: str) -> LogEntry:
        known = tuple(self.inner_node_ids())
        leaders = self._leader_nodes()
        non_leaders = tuple(n for n in known if n not in leaders)
        valid(node_id, lambda: leaders)
        invalid(node_id, lambda: ("unknown_node",) + non_leaders)
        valid(command, lambda: ("cmd_a", "cmd_b"))
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.propose.known_node]
        require_arg(node_id in leaders, error=NotLeaderError)  # [slug:raft_lite.propose.leader_only]
        require_arg(self.inner_has_quorum(node_id), error=QuorumUnavailableError)  # [slug:raft_lite.propose.quorum_required]
        require_arg(len(command) > 0)
        before_last_idx = self.inner_get_last_log_index(node_id)
        before_term = self.inner_get_current_term(node_id)
        ret = self.inner_propose(node_id, command)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        assert ret.term == before_term and ret.index == before_last_idx + 1 and after_last_idx == ret.index  # [slug:raft_lite.propose.append_entry]
        assert after_commit <= after_last_idx
        return ret

    @transition(RaftCluster.append_entries)
    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        known = tuple(self.inner_node_ids())
        valid(node_id, lambda: known)
        invalid(node_id, lambda: ("unknown_node",))
        valid(term, lambda: (0, 1, 2))
        valid(leader_id, lambda: known)
        invalid(leader_id, lambda: ("unknown_leader",))
        valid(prev_log_index, lambda: (0, 1))
        valid(prev_log_term, lambda: (0, 1))
        valid(entries, lambda: ((), (LogEntry(1, 1, "x"),)))
        valid(leader_commit, lambda: (0, 1))
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        require_arg(term >= 0)
        require_arg(leader_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        require_arg(prev_log_index >= 0)
        require_arg(prev_log_term >= 0)
        require_arg(len(entries) >= 0)
        require_arg(leader_commit >= 0)

        before_term = self.inner_get_current_term(node_id)
        before_commit = self.inner_get_commit_index(node_id)
        ret = self.inner_append_entries(
            node_id, term, leader_id, prev_log_index, prev_log_term, entries, leader_commit
        )
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        assert after_term >= before_term and after_commit <= after_last_idx and after_commit >= before_commit
        if term < before_term:
            assert (not ret.success) and ret.term == before_term  # [slug:raft_lite.append.stale_term]
        else:
            assert after_role == NodeRole.FOLLOWER or after_term > term  # [slug:raft_lite.append.step_down]
            if not ret.success:
                assert ret.match_index == 0  # [slug:raft_lite.append.log_matching]
            else:
                assert ret.match_index == after_last_idx  # [slug:raft_lite.append.truncate_and_append]
        return ret

    @transition(RaftCluster.advance_commit)
    def advance_commit(self, node_id: str) -> int:
        known = tuple(self.inner_node_ids())
        leaders = self._leader_nodes()
        non_leaders = tuple(n for n in known if n not in leaders)
        valid(node_id, lambda: leaders)
        invalid(node_id, lambda: ("unknown_node",) + non_leaders)
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.commit.known_node]
        require_arg(node_id in leaders, error=NotLeaderError)  # [slug:raft_lite.commit.leader_only]
        before_commit = self.inner_get_commit_index(node_id)
        ret = self.inner_advance_commit(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        assert ret == after_commit and after_commit >= before_commit and after_commit <= after_last_idx  # [slug:raft_lite.commit.figure8_majority]
        return ret

    @transition(RaftCluster.compact_log)
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        known = tuple(self.inner_node_ids())
        valid(node_id, lambda: known)
        invalid(node_id, lambda: ("unknown_node",))
        require_arg(node_id in known, error=UnknownClusterNodeError)  # [slug:raft_lite.compact.known_node]
        last_inc = self.inner_get_last_included_index(node_id)
        commit_idx = self.inner_get_commit_index(node_id)
        valid_bounds = tuple(range(last_inc + 1, commit_idx + 1))
        valid(up_to_index, lambda: valid_bounds)
        invalid(up_to_index, lambda: (0, commit_idx + 1))
        require_arg(last_inc < up_to_index <= commit_idx, error=InvalidCompactionError)  # [slug:raft_lite.compact.valid_bounds]
        self.inner_compact_log(node_id, up_to_index)
        after_inc = self.inner_get_last_included_index(node_id)
        assert after_inc == up_to_index  # [slug:raft_lite.compact.trim_prefix]


@dataclass
class _FakeNode:
    role: NodeRole = NodeRole.FOLLOWER
    current_term: int = 0
    voted_for: Optional[str] = None
    log: List[LogEntry] = field(default_factory=list)
    commit_index: int = 0
    last_applied: int = 0
    last_included_index: int = 0
    last_included_term: int = 0
    match_index: Dict[str, int] = field(default_factory=dict)


@dataclass
class RaftClusterState:
    """In-memory fake state for RaftCluster."""

    nodes: Dict[str, _FakeNode] = field(default_factory=dict)
    partitions: Set[Tuple[str, str]] = field(default_factory=set)


class RaftClusterFakeStateMachine(RaftClusterStateMachine):
    """Stateful fake state machine for RaftCluster."""

    def make_initial_state(self) -> RaftClusterState:
        return RaftClusterState()

    @transition.initial_seeding()
    def seed_three_node_cluster(self) -> None:
        self.inner_register_node("n1")
        self.inner_register_node("n2")
        self.inner_register_node("n3")
        self.inner_start_election("n1")
        e1 = self.inner_propose("n1", "init")
        self.inner_append_entries("n2", 1, "n1", 0, 0, (e1,), 0)
        self.inner_advance_commit("n1")

    @transition.seeding()
    def seed_partition_quorum_loss(self) -> None:
        if "n1" in self.state.nodes and "n2" in self.state.nodes and "n3" in self.state.nodes:
            self.inner_partition("n1", "n2")
            self.inner_partition("n1", "n3")

    @staticmethod
    def _pair(a: str, b: str) -> Tuple[str, str]:
        return (a, b) if a <= b else (b, a)

    def _last_idx(self, st: _FakeNode) -> int:
        return st.log[-1].index if st.log else st.last_included_index

    def _last_term(self, st: _FakeNode) -> int:
        return st.log[-1].term if st.log else st.last_included_term

    def _term_at(self, st: _FakeNode, idx: int) -> Optional[int]:
        if idx == 0:
            return 0
        if idx == st.last_included_index:
            return st.last_included_term
        if idx < st.last_included_index:
            return None
        off = idx - st.last_included_index - 1
        return st.log[off].term if 0 <= off < len(st.log) else None

    def inner_node_ids(self) -> Sequence[str]:
        return tuple(sorted(self.state.nodes.keys()))

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        return self._pair(node_a, node_b) in self.state.partitions

    def inner_get_role(self, node_id: str) -> NodeRole:
        return self.state.nodes[node_id].role

    def inner_get_current_term(self, node_id: str) -> int:
        return self.state.nodes[node_id].current_term

    def inner_get_commit_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].commit_index

    def inner_get_last_included_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].last_included_index

    def inner_get_last_log_index(self, node_id: str) -> int:
        return self._last_idx(self.state.nodes[node_id])

    def inner_get_last_log_term(self, node_id: str) -> int:
        return self._last_term(self.state.nodes[node_id])

    def inner_has_quorum(self, node_id: str) -> bool:
        reachable = 1 + sum(
            1
            for peer in self.state.nodes
            if peer != node_id and self._pair(node_id, peer) not in self.state.partitions
        )
        return reachable > len(self.state.nodes) // 2

    def inner_register_node(self, node_id: str) -> None:
        self.state.nodes[node_id] = _FakeNode()

    def inner_partition(self, node_a: str, node_b: str) -> None:
        self.state.partitions.add(self._pair(node_a, node_b))

    def inner_heal(self, node_a: str, node_b: str) -> None:
        self.state.partitions.discard(self._pair(node_a, node_b))

    def inner_start_election(self, node_id: str) -> int:
        st = self.state.nodes[node_id]
        st.current_term += 1
        st.role = NodeRole.CANDIDATE
        st.voted_for = node_id
        t = st.current_term
        li = self._last_idx(st)
        lt = self._last_term(st)
        votes = 1
        for peer in sorted(self.state.nodes.keys()):
            if peer == node_id or self._pair(node_id, peer) in self.state.partitions:
                continue
            res = self.inner_handle_request_vote(peer, t, node_id, li, lt)
            if res.vote_granted:
                votes += 1
        if votes > len(self.state.nodes) // 2:
            st.role = NodeRole.LEADER
            st.match_index = {p: 0 for p in self.state.nodes}
            st.match_index[node_id] = li
        return st.current_term

    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        st = self.state.nodes[node_id]
        if term < st.current_term:
            return VoteResult(term=st.current_term, vote_granted=False)
        if term > st.current_term:
            st.current_term = term
            st.role = NodeRole.FOLLOWER
            st.voted_for = None
        up_to_date = (last_log_term > self._last_term(st)) or (
            last_log_term == self._last_term(st) and last_log_index >= self._last_idx(st)
        )
        if (st.voted_for is None or st.voted_for == candidate_id) and up_to_date:
            st.voted_for = candidate_id
            return VoteResult(term=st.current_term, vote_granted=True)
        return VoteResult(term=st.current_term, vote_granted=False)

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        st = self.state.nodes[node_id]
        idx = self._last_idx(st) + 1
        entry = LogEntry(term=st.current_term, index=idx, command=command)
        st.log.append(entry)
        st.match_index[node_id] = idx
        return entry

    def inner_append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        st = self.state.nodes[node_id]
        lst = self.state.nodes[leader_id]
        if term < st.current_term:
            return AppendResult(term=st.current_term, success=False, match_index=0)
        if term > st.current_term:
            st.current_term = term
            st.role = NodeRole.FOLLOWER
            st.voted_for = None
        elif st.role == NodeRole.CANDIDATE:
            st.role = NodeRole.FOLLOWER
        if prev_log_index > 0:
            if prev_log_index < st.last_included_index:
                return AppendResult(term=st.current_term, success=False, match_index=0)
            mt = self._term_at(st, prev_log_index)
            if mt is None or mt != prev_log_term:
                return AppendResult(term=st.current_term, success=False, match_index=0)
        for idx, e in enumerate(entries):
            et = self._term_at(st, e.index)
            if et is not None:
                if et != e.term:
                    cut = e.index - st.last_included_index - 1
                    if cut >= 0:
                        del st.log[cut:]
                    st.log.extend(entries[idx:])
                    break
            else:
                st.log.extend(entries[idx:])
                break
        last_new = entries[-1].index if entries else prev_log_index
        if leader_commit > st.commit_index:
            st.commit_index = min(leader_commit, last_new)
            st.last_applied = max(st.last_applied, st.commit_index)
        mi = self._last_idx(st)
        if lst.role == NodeRole.LEADER and lst.current_term == term:
            lst.match_index[node_id] = mi
        return AppendResult(term=st.current_term, success=True, match_index=mi)

    def inner_advance_commit(self, node_id: str) -> int:
        st = self.state.nodes[node_id]
        maj = len(self.state.nodes) // 2 + 1
        for cand in range(self._last_idx(st), st.commit_index, -1):
            if self._term_at(st, cand) != st.current_term:
                continue
            rep = sum(1 for p in self.state.nodes if st.match_index.get(p, 0) >= cand)
            if rep >= maj:
                st.commit_index = cand
                st.last_applied = max(st.last_applied, cand)
                break
        return st.commit_index

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        st = self.state.nodes[node_id]
        t = self._term_at(st, up_to_index)
        if t is not None:
            st.last_included_term = t
        st.last_included_index = up_to_index
        st.log = [e for e in st.log if e.index > up_to_index]


FakeRaftCluster = synthesize_fake(RaftClusterFakeStateMachine)


def make_raft_cluster_fake(state: Optional[RaftClusterState] = None) -> Any:
    return FakeRaftCluster(state=state or RaftClusterState())


FakeRaftClusterFuzzTest = compile_hypothesis_test_case(
    RaftClusterFakeStateMachine,
    name="FakeRaftClusterFuzzTest",
)


class TestRaftClusterFake(unittest.TestCase):
    """Covers RaftCluster fake transitions."""

    def test_fake_raft_lifecycle(self) -> None:
        sm = RaftClusterFakeStateMachine()
        sm.seed_three_node_cluster()
        fake = make_raft_cluster_fake(sm.state)
        self.assertEqual(sm.inner_get_role("n1"), NodeRole.LEADER)
        self.assertEqual(sm.inner_get_commit_index("n1"), 1)
        fake.compact_log("n1", 1)
        self.assertEqual(sm.inner_get_last_included_index("n1"), 1)
        fake.partition("n1", "n2")
        fake.heal("n1", "n2")

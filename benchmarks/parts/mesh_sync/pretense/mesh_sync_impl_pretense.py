"""Implementation pretense verification for mesh_sync_impl."""

from typing import Any
import unittest

from pretense import bind_sut, compile_hypothesis_test_case
from benchmarks.parts.mesh_sync.lib.mesh_sync import (
    BatchMutation,
    CrdtCluster,
    DuplicateReplicaError,
    InvalidBatchError,
    InvalidKeyError,
    InvalidWatermarkError,
    SyncDelta,
    SyncStatus,
    UnknownReplicaError,
)
from benchmarks.parts.mesh_sync.lib.mesh_sync_impl import CrdtClusterImpl
from benchmarks.parts.mesh_sync.pretense.mesh_sync_pretense import (
    CrdtClusterStateMachine,
)


@bind_sut(CrdtCluster)
class CrdtClusterImplStateMachine(CrdtClusterStateMachine):
    """Real-SUT state machine binding CrdtCluster operations via @bind_sut."""


def make_sut() -> CrdtCluster:
    return CrdtClusterImpl()


CrdtClusterImplFuzzTest = compile_hypothesis_test_case(
    CrdtClusterImplStateMachine,
    sut_factory=make_sut,
    name="CrdtClusterImplFuzzTest",
)


class TestCrdtClusterImplReal(unittest.TestCase):
    """Real-SUT scenario tests for CrdtClusterImpl."""

    def setUp(self) -> None:
        self.sut = make_sut()
        self.sm = CrdtClusterImplStateMachine()
        self.checked = self.sm.as_checked(CrdtCluster, self.sut)

    def test_causal_barrier_sync_and_no_resurrection(self) -> None:
        self.checked.register_replica("r1")
        self.checked.register_replica("r2")
        d1 = self.checked.put("r1", "k1", "v1")
        d2 = self.checked.put("r1", "k2", "v2")
        assert self.checked.deliver_delta("r2", d2) == SyncStatus.BUFFERED
        assert self.checked.deliver_delta("r2", d1) == SyncStatus.APPLIED
        assert self.checked.merkle_root("r1") == self.checked.merkle_root("r2")
        self.checked.delete("r1", "k1")
        self.checked.sync_pair("r1", "r2")
        assert self.checked.compact_tombstones("r1", (("r1", 3),)) == 1
        assert self.checked.deliver_delta("r1", d1) == SyncStatus.IGNORED
        assert self.checked.get("r1", "k1") is None

    def test_error_paths(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(DuplicateReplicaError).register_replica("r1")

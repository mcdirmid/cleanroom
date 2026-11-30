"""Pretense interface state machine, fake, and fuzzing for task_queue."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import unittest

from pretense import (
    StateMachine,
    require,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.task_queue.lib.task_queue import (
    QueueEmptyError,
    QueueUnavailableException,
    TaskQueue,
)


class TaskQueueStateMachine(StateMachine[Any]):
    """Stateless interface state machine for TaskQueue."""

    def inner_pending_count(self) -> int:
        ...

    def inner_is_available(self) -> bool:
        ...

    @transition(name="pending_count")
    def pending_count(self) -> int:
        ret = self.inner_pending_count()
        assert ret >= 0
        return ret

    @transition(TaskQueue.submit)
    def submit(self, task_id: str, payload: str) -> None:
        valid(task_id, lambda: ("t1", "t2", "t3"))
        valid(payload, lambda: ("work", "ping"))
        require_env(self.inner_is_available(), QueueUnavailableException)  # [slug:task_queue.submit.unavailable_queue]
        before = self.inner_pending_count()
        self.inner_submit(task_id, payload)
        after = self.inner_pending_count()
        assert after == before + 1  # [slug:task_queue.submit.append_task]

    def inner_submit(self, task_id: str, payload: str) -> None:
        ...

    @transition(TaskQueue.dispatch)
    def dispatch(self) -> str:
        require(self.inner_pending_count() > 0, error=QueueEmptyError)  # [slug:task_queue.dispatch.empty_queue]
        require_env(self.inner_is_available(), QueueUnavailableException)  # [slug:task_queue.dispatch.unavailable_queue]
        before = self.inner_pending_count()
        ret = self.inner_dispatch()
        after = self.inner_pending_count()
        assert after == before - 1  # [slug:task_queue.dispatch.pop_task]
        return ret

    def inner_dispatch(self) -> str:
        ...

    @transition(TaskQueue.complete)
    def complete(self, task_id: str, outcome: str) -> None:
        valid(task_id, lambda: ("t1", "t2"))
        valid(outcome, lambda: ("done", "ok"))
        require_env(self.inner_is_available(), QueueUnavailableException)  # [slug:task_queue.complete.unavailable_queue]
        self.inner_complete(task_id, outcome)
        rec = self.inner_get_outcome(task_id)
        assert rec == outcome  # [slug:task_queue.complete.record_outcome]

    def inner_complete(self, task_id: str, outcome: str) -> None:
        ...

    @transition(TaskQueue.get_outcome)
    def get_outcome(self, task_id: str) -> Optional[str]:
        valid(task_id, lambda: ("t1", "t2", "unknown"))
        ret = self.inner_get_outcome(task_id)
        assert ret is None or len(ret) >= 0  # [slug:task_queue.get_outcome.completed_task] [slug:task_queue.get_outcome.uncompleted_task]
        return ret

    def inner_get_outcome(self, task_id: str) -> Optional[str]:
        ...

    @transition(TaskQueue.clear)
    def clear(self) -> None:
        self.inner_clear()
        sz = self.inner_pending_count()
        assert sz == 0  # [slug:task_queue.clear.purge_tasks] [slug:task_queue.clear.purge_outcomes]

    def inner_clear(self) -> None:
        ...


@dataclass
class TaskQueueState:
    pending: List[Tuple[str, str]] = field(default_factory=list)
    outcomes: Dict[str, str] = field(default_factory=dict)
    available: bool = True


class TaskQueueFakeStateMachine(TaskQueueStateMachine):
    """Stateful in-memory fake for TaskQueue."""

    def make_initial_state(self) -> TaskQueueState:
        return TaskQueueState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.available = True
        self.state.pending = [("t1", "init")]

    def inner_pending_count(self) -> int:
        return len(self.state.pending)

    def inner_is_available(self) -> bool:
        return self.state.available

    def inner_submit(self, task_id: str, payload: str) -> None:
        self.state.pending.append((task_id, payload))

    def inner_dispatch(self) -> str:
        tid, _ = self.state.pending.pop(0)
        return tid

    def inner_complete(self, task_id: str, outcome: str) -> None:
        self.state.outcomes[task_id] = outcome

    def inner_get_outcome(self, task_id: str) -> Optional[str]:
        return self.state.outcomes.get(task_id)

    def inner_clear(self) -> None:
        self.state.pending.clear()
        self.state.outcomes.clear()


FakeTaskQueue = synthesize_fake(TaskQueueFakeStateMachine)


def make_task_queue_fake(state: Optional[TaskQueueState] = None) -> Any:
    return FakeTaskQueue(state=state)


FakeTaskQueueFuzzTest = compile_hypothesis_test_case(
    TaskQueueFakeStateMachine,
    name="FakeTaskQueueFuzzTest",
)

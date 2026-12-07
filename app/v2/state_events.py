"""Append-only session publication history, independent of the current snapshot.

The memory implementation is owned by MemoryStores and uses its publication
lock. It is not a second transaction boundary or a durable database.
"""

from datetime import datetime, timezone

from pydantic import AwareDatetime, Field, model_validator

from .contracts import Contract, Identifier, RequestContext
from .state import SessionState, SessionVersion, TaskFocus, TaskStateChange


class TaskRevisionEvent(Contract):
    task_id: Identifier
    change: TaskStateChange


class StatePublicationEvent(Contract):
    session_id: Identifier
    customer_id: Identifier
    request_id: Identifier
    previous_version: SessionVersion
    version: SessionVersion
    recorded_at: AwareDatetime
    task_changes: list[TaskRevisionEvent] = Field(default_factory=list)
    focus_before: TaskFocus | None = None
    focus_after: TaskFocus | None = None

    @model_validator(mode="after")
    def check_publication(self):
        if self.version != self.previous_version + 1:
            raise ValueError("Publication versions must be contiguous.")
        if len({item.task_id for item in self.task_changes}) != len(self.task_changes):
            raise ValueError("A publication may contain only one revision per task.")
        if any(item.change.request_id != self.request_id for item in self.task_changes):
            raise ValueError("Task revision must belong to this publication request.")
        return self


def publication_event(context: RequestContext, before: SessionState, after: SessionState,
                      changes: list[TaskRevisionEvent]) -> StatePublicationEvent:
    return StatePublicationEvent(
        session_id=context.session_id, customer_id=context.customer_id,
        request_id=context.request_id, previous_version=before.version,
        version=after.version, recorded_at=datetime.now(timezone.utc),
        task_changes=changes, focus_before=before.focus, focus_after=after.focus,
    ).model_copy(deep=True)


def snapshot_only(state: SessionState) -> SessionState:
    """Storage representation; not a hydrated runtime task history."""
    return state.model_copy(update={
        "tasks": [task.model_copy(update={"state_changes": []}) for task in state.tasks],
    }, deep=True)


class MemoryStateEvents:
    """Private per-session log. All methods require the owner's publication lock."""

    def __init__(self):
        self._events: list[StatePublicationEvent] = []
        self._task_changes: dict[str, list[TaskStateChange]] = {}

    def append(self, event: StatePublicationEvent) -> None:
        previous_version = self._events[-1].version if self._events else 0
        if event.previous_version != previous_version:
            raise ValueError("Event log version does not match the snapshot.")
        if self._events and (event.session_id, event.customer_id) != (
            self._events[0].session_id, self._events[0].customer_id,
        ):
            raise ValueError("Event log owner cannot change.")
        # Validate all revisions before mutating either index.
        for item in event.task_changes:
            if item.change.revision != len(self._task_changes.get(item.task_id, ())) + 1:
                raise ValueError("Event log task revisions must be contiguous.")
        stored = event.model_copy(deep=True)
        self._events.append(stored)
        for item in stored.task_changes:
            self._task_changes.setdefault(item.task_id, []).append(item.change)

    def hydrate(self, snapshot: SessionState) -> SessionState:
        """Compatibility projection for existing runtime/history consumers."""
        version = self._events[-1].version if self._events else 0
        if snapshot.version != version:
            raise ValueError("Snapshot and event log versions differ.")
        tasks = []
        for task in snapshot.tasks:
            history = self._task_changes.get(task.task_id, ())
            if len(history) != task.revision:
                raise ValueError("Snapshot and event log task revisions differ.")
            tasks.append(task.model_copy(update={"state_changes": list(history)}, deep=True))
        return snapshot.model_copy(update={"tasks": tasks}, deep=True)

    def list(self, *, after_version: int = 0, limit: int = 100) -> tuple[StatePublicationEvent, ...]:
        if after_version < 0 or not 1 <= limit <= 1000:
            raise ValueError("Invalid event history page.")
        # Version 1 occupies index 0; each committed publication has one event.
        return tuple(event.model_copy(deep=True)
                     for event in self._events[after_version:after_version + limit])

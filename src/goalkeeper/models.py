"""Domain models: the goals -> projects -> tasks hierarchy plus an append-only event log.

These are the storage/contract shapes (persisted by `store/`, rendered by `report.py`).
LLM-facing "draft" schemas live separately in `agents/schemas.py`.
"""

from __future__ import annotations

import uuid
from datetime import date as Date
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


def gen_id() -> str:
    return uuid.uuid4().hex[:8]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Priority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class Status(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"  # started but not finished
    DONE = "done"


class EventKind(str, Enum):
    CREATED = "created"
    STARTED = "started"
    COMPLETED = "completed"
    MODIFIED = "modified"


class Goal(BaseModel):
    """A future plan / top-level category that projects roll up into."""

    id: str = Field(default_factory=gen_id)
    title: str
    description: str = ""
    horizon: Date | None = None  # target date for the goal, if any
    priority: Priority = Priority.NONE
    status: Status = Status.PENDING
    created_at: str = Field(default_factory=now_iso)


class Project(BaseModel):
    """A concrete effort assigned to a goal; holds tasks."""

    id: str = Field(default_factory=gen_id)
    goal_id: str | None = None
    title: str
    description: str = ""
    status: Status = Status.PENDING
    created_at: str = Field(default_factory=now_iso)


class Task(BaseModel):
    """The unit of work. `seq` is a small int the CLI uses for references."""

    id: str = Field(default_factory=gen_id)
    seq: int = 0
    project_id: str | None = None
    title: str
    description: str = ""
    status: Status = Status.PENDING
    priority: Priority = Priority.NONE
    due: Date | None = None
    estimate_minutes: int | None = None
    tags: list[str] = Field(default_factory=list)
    depends: list[str] = Field(default_factory=list)  # task ids this one waits on
    created_at: str = Field(default_factory=now_iso)
    started_at: str | None = None
    completed_at: str | None = None
    urgency: float = 0.0  # cached; recomputed by the service/urgency layer


class Event(BaseModel):
    """Append-only record of a task lifecycle moment — the raw signal for calibration.

    `urgency_rank_at` / `ready_count_at` capture where the task sat in the urgency-sorted
    ready list at the moment of the event, so calibration can compare predicted rank against
    the order tasks were actually completed.
    """

    id: str = Field(default_factory=gen_id)
    ts: str = Field(default_factory=now_iso)
    task_id: str
    kind: EventKind
    urgency_at: float | None = None
    urgency_rank_at: int | None = None  # 1-based rank among ready tasks
    ready_count_at: int | None = None  # size of the ready list at that moment

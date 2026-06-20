"""Storage backend selection.

`get_store()` returns the active backend: a MongoStore when MONGODB_URI is set and reachable,
otherwise the local SQLite store (always works offline). Both expose the same method surface
(see the `Store` protocol), so callers are backend-agnostic — mirroring StockResearchAgent.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Protocol

from ..config import load_settings
from ..models import Event, Goal, Project, Task

log = logging.getLogger("goalkeeper")


class Store(Protocol):
    # goals
    def add_goal(self, goal: Goal) -> Goal: ...
    def get_goal(self, goal_id: str) -> Goal | None: ...
    def list_goals(self) -> list[Goal]: ...
    def update_goal(self, goal: Goal) -> None: ...
    def delete_goal(self, goal_id: str) -> None: ...
    # projects
    def add_project(self, project: Project) -> Project: ...
    def get_project(self, project_id: str) -> Project | None: ...
    def list_projects(self, goal_id: str | None = None) -> list[Project]: ...
    def update_project(self, project: Project) -> None: ...
    def delete_project(self, project_id: str) -> None: ...
    # tasks
    def add_task(self, task: Task) -> Task: ...
    def get_task(self, id_or_seq: str | int) -> Task | None: ...
    def list_tasks(self, project_id: str | None = None, status: str | None = None) -> list[Task]: ...
    def update_task(self, task: Task) -> None: ...
    def delete_task(self, task_id: str) -> None: ...
    def next_seq(self) -> int: ...
    # events
    def log_event(self, event: Event) -> None: ...
    def all_events(self) -> list[Event]: ...
    def events_for(self, task_id: str) -> list[Event]: ...


@lru_cache(maxsize=1)
def get_store() -> Store:
    uri = os.environ.get("MONGODB_URI")
    if uri:
        try:
            from .mongo import MongoStore

            # Use a GoalKeeper-specific database so we never co-mingle with another app that
            # shares the same Atlas cluster (e.g. StockResearchAgent's MONGODB_DB). Only an
            # explicit GOALKEEPER_MONGODB_DB overrides the dedicated default.
            dbname = os.environ.get("GOALKEEPER_MONGODB_DB", "goalkeeper")
            store = MongoStore(uri, dbname)
            log.info("Using MongoDB backend (db=%s).", dbname)
            return store
        except Exception as e:  # unreachable / auth / driver missing -> fall back
            log.warning("MongoDB unavailable (%s); falling back to SQLite.", e)
    from .db import SQLiteStore

    return SQLiteStore(load_settings().db_full_path)


def active_backend_name() -> str:
    return "mongodb" if type(get_store()).__name__ == "MongoStore" else "sqlite"

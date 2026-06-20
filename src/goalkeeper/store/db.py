"""SQLite backend — the offline default, API-compatible with MongoStore.

Each entity is stored as its full JSON document plus a few summary columns used for
filtering (status, project_id, goal_id, seq). Volumes are small (a personal task list), so
this stays simple and correct. Schema creation is idempotent.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..models import Event, Goal, Project, Task

_SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    id          TEXT PRIMARY KEY,
    status      TEXT,
    doc_json    TEXT NOT NULL,
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    goal_id     TEXT,
    status      TEXT,
    doc_json    TEXT NOT NULL,
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    seq         INTEGER UNIQUE,
    project_id  TEXT,
    status      TEXT,
    doc_json    TEXT NOT NULL,
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id          TEXT PRIMARY KEY,
    task_id     TEXT,
    ts          TEXT,
    doc_json    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_proj_goal ON projects(goal_id);
CREATE INDEX IF NOT EXISTS idx_task_proj ON tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_event_task ON events(task_id);
"""


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    # ---- goals -------------------------------------------------------------------------
    def add_goal(self, goal: Goal) -> Goal:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO goals (id, status, doc_json, created_at) VALUES (?,?,?,?)",
                (goal.id, goal.status.value, goal.model_dump_json(), goal.created_at),
            )
        return goal

    def get_goal(self, goal_id: str) -> Goal | None:
        with self._connect() as conn:
            row = conn.execute("SELECT doc_json FROM goals WHERE id = ?", (goal_id,)).fetchone()
        return Goal.model_validate_json(row["doc_json"]) if row else None

    def list_goals(self) -> list[Goal]:
        with self._connect() as conn:
            rows = conn.execute("SELECT doc_json FROM goals ORDER BY created_at").fetchall()
        return [Goal.model_validate_json(r["doc_json"]) for r in rows]

    def update_goal(self, goal: Goal) -> None:
        self.add_goal(goal)

    def delete_goal(self, goal_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))

    # ---- projects ----------------------------------------------------------------------
    def add_project(self, project: Project) -> Project:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO projects (id, goal_id, status, doc_json, created_at) "
                "VALUES (?,?,?,?,?)",
                (project.id, project.goal_id, project.status.value,
                 project.model_dump_json(), project.created_at),
            )
        return project

    def get_project(self, project_id: str) -> Project | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT doc_json FROM projects WHERE id = ?", (project_id,)).fetchone()
        return Project.model_validate_json(row["doc_json"]) if row else None

    def list_projects(self, goal_id: str | None = None) -> list[Project]:
        with self._connect() as conn:
            if goal_id is None:
                rows = conn.execute("SELECT doc_json FROM projects ORDER BY created_at").fetchall()
            else:
                rows = conn.execute(
                    "SELECT doc_json FROM projects WHERE goal_id = ? ORDER BY created_at",
                    (goal_id,)).fetchall()
        return [Project.model_validate_json(r["doc_json"]) for r in rows]

    def update_project(self, project: Project) -> None:
        self.add_project(project)

    def delete_project(self, project_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    # ---- tasks -------------------------------------------------------------------------
    def next_seq(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(seq) AS m FROM tasks").fetchone()
        return (row["m"] or 0) + 1

    def add_task(self, task: Task) -> Task:
        if not task.seq:
            task.seq = self.next_seq()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO tasks (id, seq, project_id, status, doc_json, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (task.id, task.seq, task.project_id, task.status.value,
                 task.model_dump_json(), task.created_at),
            )
        return task

    def get_task(self, id_or_seq: str | int) -> Task | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT doc_json FROM tasks WHERE id = ?", (str(id_or_seq),)).fetchone()
            if row is None and str(id_or_seq).isdigit():
                row = conn.execute(
                    "SELECT doc_json FROM tasks WHERE seq = ?", (int(id_or_seq),)).fetchone()
        return Task.model_validate_json(row["doc_json"]) if row else None

    def list_tasks(self, project_id: str | None = None, status: str | None = None) -> list[Task]:
        clauses, params = [], []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT doc_json FROM tasks{where} ORDER BY seq", params).fetchall()
        return [Task.model_validate_json(r["doc_json"]) for r in rows]

    def update_task(self, task: Task) -> None:
        self.add_task(task)

    def delete_task(self, task_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    # ---- events ------------------------------------------------------------------------
    def log_event(self, event: Event) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO events (id, task_id, ts, doc_json) VALUES (?,?,?,?)",
                (event.id, event.task_id, event.ts, event.model_dump_json()),
            )

    def all_events(self) -> list[Event]:
        with self._connect() as conn:
            rows = conn.execute("SELECT doc_json FROM events ORDER BY ts").fetchall()
        return [Event.model_validate_json(r["doc_json"]) for r in rows]

    def events_for(self, task_id: str) -> list[Event]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT doc_json FROM events WHERE task_id = ? ORDER BY ts", (task_id,)).fetchall()
        return [Event.model_validate_json(r["doc_json"]) for r in rows]

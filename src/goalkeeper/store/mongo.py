"""MongoDB backend, API-compatible with the SQLite SQLiteStore.

Each entity is stored as one document (its natural nested shape) in a collection named for
its type. Connection comes from MONGODB_URI (e.g. an Atlas SRV string); never committed.
A `client` may be injected for testing (mongomock).
"""

from __future__ import annotations

from ..models import Event, Goal, Project, Task


def _clean(doc: dict) -> dict:
    """Drop Mongo's _id so the dict validates straight back into a Pydantic model."""
    return {k: v for k, v in doc.items() if k != "_id"}


class MongoStore:
    def __init__(self, uri: str | None = None, dbname: str = "goalkeeper", client=None):
        if client is None:
            from pymongo import MongoClient

            client = MongoClient(uri, serverSelectionTimeoutMS=4000, appname="goalkeeper")
            client.admin.command("ping")  # fail fast so callers can fall back to SQLite
        self.client = client
        db = client[dbname]
        self.goals = db["goals"]
        self.projects = db["projects"]
        self.tasks = db["tasks"]
        self.events = db["events"]
        self.projects.create_index("goal_id")
        self.tasks.create_index("project_id")
        self.tasks.create_index("seq", unique=True)
        self.events.create_index("task_id")

    # ---- goals -------------------------------------------------------------------------
    def add_goal(self, goal: Goal) -> Goal:
        doc = goal.model_dump(mode="json")
        doc["_id"] = goal.id
        self.goals.replace_one({"_id": goal.id}, doc, upsert=True)
        return goal

    def get_goal(self, goal_id: str) -> Goal | None:
        doc = self.goals.find_one({"_id": goal_id})
        return Goal.model_validate(_clean(doc)) if doc else None

    def list_goals(self) -> list[Goal]:
        return [Goal.model_validate(_clean(d)) for d in self.goals.find(sort=[("created_at", 1)])]

    def update_goal(self, goal: Goal) -> None:
        self.add_goal(goal)

    def delete_goal(self, goal_id: str) -> None:
        self.goals.delete_one({"_id": goal_id})

    # ---- projects ----------------------------------------------------------------------
    def add_project(self, project: Project) -> Project:
        doc = project.model_dump(mode="json")
        doc["_id"] = project.id
        self.projects.replace_one({"_id": project.id}, doc, upsert=True)
        return project

    def get_project(self, project_id: str) -> Project | None:
        doc = self.projects.find_one({"_id": project_id})
        return Project.model_validate(_clean(doc)) if doc else None

    def list_projects(self, goal_id: str | None = None) -> list[Project]:
        query = {} if goal_id is None else {"goal_id": goal_id}
        return [
            Project.model_validate(_clean(d))
            for d in self.projects.find(query, sort=[("created_at", 1)])
        ]

    def update_project(self, project: Project) -> None:
        self.add_project(project)

    def delete_project(self, project_id: str) -> None:
        self.projects.delete_one({"_id": project_id})

    # ---- tasks -------------------------------------------------------------------------
    def next_seq(self) -> int:
        top = self.tasks.find_one(sort=[("seq", -1)])
        return ((top.get("seq") if top else 0) or 0) + 1

    def add_task(self, task: Task) -> Task:
        if not task.seq:
            task.seq = self.next_seq()
        doc = task.model_dump(mode="json")
        doc["_id"] = task.id
        self.tasks.replace_one({"_id": task.id}, doc, upsert=True)
        return task

    def get_task(self, id_or_seq: str | int) -> Task | None:
        doc = self.tasks.find_one({"_id": str(id_or_seq)})
        if doc is None and str(id_or_seq).isdigit():
            doc = self.tasks.find_one({"seq": int(id_or_seq)})
        return Task.model_validate(_clean(doc)) if doc else None

    def list_tasks(self, project_id: str | None = None, status: str | None = None) -> list[Task]:
        query: dict = {}
        if project_id is not None:
            query["project_id"] = project_id
        if status is not None:
            query["status"] = status
        return [Task.model_validate(_clean(d)) for d in self.tasks.find(query, sort=[("seq", 1)])]

    def update_task(self, task: Task) -> None:
        self.add_task(task)

    def delete_task(self, task_id: str) -> None:
        self.tasks.delete_one({"_id": task_id})

    # ---- events ------------------------------------------------------------------------
    def log_event(self, event: Event) -> None:
        doc = event.model_dump(mode="json")
        doc["_id"] = event.id
        self.events.replace_one({"_id": event.id}, doc, upsert=True)

    def all_events(self) -> list[Event]:
        return [Event.model_validate(_clean(d)) for d in self.events.find(sort=[("ts", 1)])]

    def events_for(self, task_id: str) -> list[Event]:
        return [
            Event.model_validate(_clean(d))
            for d in self.events.find({"task_id": task_id}, sort=[("ts", 1)])
        ]

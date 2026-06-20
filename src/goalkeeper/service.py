"""Deterministic orchestration over the store + urgency engine.

This is the only layer that mutates state for the deterministic commands. It resolves the
dependency graph and goal-priority inheritance needed to score urgency, maintains the
ready-list, and logs an Event (with the task's urgency rank at that moment) on create / start
/ complete — that rank-vs-completion-order signal is what `calibrate.py` later consumes. No
LLM here.
"""

from __future__ import annotations

from datetime import date as Date

from .config import UrgencyConfig, load_settings
from .models import Event, EventKind, Goal, Priority, Project, Status, Task, now_iso
from .store import Store, get_store
from .urgency import urgency


class Service:
    def __init__(self, store: Store | None = None, coeffs: UrgencyConfig | None = None):
        self.store = store or get_store()
        self.coeffs = coeffs or load_settings().urgency

    # ---- goals -------------------------------------------------------------------------
    def add_goal(self, title: str, *, description: str = "", priority: Priority = Priority.NONE,
                 horizon: Date | None = None) -> Goal:
        return self.store.add_goal(
            Goal(title=title, description=description, priority=priority, horizon=horizon))

    def complete_goal(self, goal_id: str) -> Goal | None:
        g = self.store.get_goal(goal_id)
        if g:
            g.status = Status.DONE
            self.store.update_goal(g)
        return g

    def list_goals(self) -> list[Goal]:
        return self.store.list_goals()

    def get_goal(self, goal_id: str) -> Goal | None:
        return self.store.get_goal(goal_id)

    def delete_goal(self, goal_id: str) -> None:
        self.store.delete_goal(goal_id)

    # ---- projects ----------------------------------------------------------------------
    def add_project(self, title: str, *, goal_id: str | None = None,
                    description: str = "") -> Project:
        return self.store.add_project(
            Project(title=title, goal_id=goal_id, description=description))

    def complete_project(self, project_id: str) -> Project | None:
        p = self.store.get_project(project_id)
        if p:
            p.status = Status.DONE
            self.store.update_project(p)
        return p

    def list_projects(self, goal_id: str | None = None) -> list[Project]:
        return self.store.list_projects(goal_id)

    def get_project(self, project_id: str) -> Project | None:
        return self.store.get_project(project_id)

    def delete_project(self, project_id: str) -> None:
        self.store.delete_project(project_id)

    # ---- tasks -------------------------------------------------------------------------
    def add_task(self, title: str, *, project_id: str | None = None,
                 priority: Priority = Priority.NONE, due: Date | None = None,
                 estimate_minutes: int | None = None, tags: list[str] | None = None,
                 depends: list[str] | None = None, now: Date | None = None) -> Task:
        task = self.store.add_task(Task(
            title=title, project_id=project_id, priority=priority, due=due,
            estimate_minutes=estimate_minutes, tags=tags or [], depends=depends or []))
        self._log(task, EventKind.CREATED, now)
        return task

    def start_task(self, id_or_seq: str | int, *, now: Date | None = None) -> Task | None:
        t = self.store.get_task(id_or_seq)
        if not t:
            return None
        t.status = Status.ACTIVE
        t.started_at = now_iso()
        self.store.update_task(t)
        self._log(t, EventKind.STARTED, now)
        return t

    def complete_task(self, id_or_seq: str | int, *, now: Date | None = None) -> Task | None:
        t = self.store.get_task(id_or_seq)
        if not t:
            return None
        self._log(t, EventKind.COMPLETED, now)  # log BEFORE transition so rank reflects it
        t.status = Status.DONE
        t.completed_at = now_iso()
        self.store.update_task(t)
        return t

    def modify_task(self, task: Task, *, now: Date | None = None) -> Task:
        self.store.update_task(task)
        self._log(task, EventKind.MODIFIED, now)
        return task

    def get_task(self, id_or_seq: str | int) -> Task | None:
        return self.store.get_task(id_or_seq)

    def delete_task(self, task_id: str) -> None:
        self.store.delete_task(task_id)

    def list_tasks(self, project_id: str | None = None, status: str | None = None) -> list[Task]:
        return self.store.list_tasks(project_id, status)

    # ---- urgency / ready-list ----------------------------------------------------------
    def _open_index(self) -> dict[str, Task]:
        """Map of all not-done tasks by id (for graph resolution)."""
        return {t.id: t for t in self.store.list_tasks() if t.status is not Status.DONE}

    def _goal_priority_for(self, task: Task,
                           project_cache: dict[str, Project | None],
                           goal_cache: dict[str, Goal | None]) -> Priority:
        if not task.project_id:
            return Priority.NONE
        if task.project_id not in project_cache:
            project_cache[task.project_id] = self.store.get_project(task.project_id)
        proj = project_cache[task.project_id]
        if not proj or not proj.goal_id:
            return Priority.NONE
        if proj.goal_id not in goal_cache:
            goal_cache[proj.goal_id] = self.store.get_goal(proj.goal_id)
        goal = goal_cache[proj.goal_id]
        return goal.priority if goal else Priority.NONE

    def score(self, now: Date | None = None) -> list[Task]:
        """Return every not-done task with its `urgency` field freshly computed."""
        now = now or Date.today()
        open_by_id = self._open_index()
        # blocking_count[t] = how many open tasks depend on t
        blocking_count: dict[str, int] = {tid: 0 for tid in open_by_id}
        for t in open_by_id.values():
            for dep in t.depends:
                if dep in open_by_id:  # dep still open -> it blocks t, and t is blocked
                    blocking_count[dep] += 1
        proj_cache: dict[str, Project | None] = {}
        goal_cache: dict[str, Goal | None] = {}
        out: list[Task] = []
        for t in open_by_id.values():
            is_blocked = any(dep in open_by_id for dep in t.depends)
            t.urgency = urgency(
                t, now=now, blocking_count=blocking_count.get(t.id, 0),
                is_blocked=is_blocked,
                goal_priority=self._goal_priority_for(t, proj_cache, goal_cache),
                coeffs=self.coeffs)
            out.append(t)
        return out

    def ready_tasks(self, now: Date | None = None) -> list[Task]:
        """Not-done, not-blocked tasks, sorted by urgency desc (seq tie-break)."""
        now = now or Date.today()
        open_by_id = self._open_index()
        scored = self.score(now)
        ready = [t for t in scored if not any(dep in open_by_id for dep in t.depends)]
        ready.sort(key=lambda t: (-t.urgency, t.seq))
        return ready

    def _log(self, task: Task, kind: EventKind, now: Date | None) -> None:
        """Record an event, capturing the task's rank in the ready-list at this moment."""
        ready = self.ready_tasks(now)
        rank = next((i + 1 for i, t in enumerate(ready) if t.id == task.id), None)
        scored = next((t for t in ready if t.id == task.id), None)
        self.store.log_event(Event(
            task_id=task.id, kind=kind,
            urgency_at=scored.urgency if scored else None,
            urgency_rank_at=rank, ready_count_at=len(ready)))

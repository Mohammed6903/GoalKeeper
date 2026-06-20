"""Backend-agnostic persistence tests (run against both SQLite and MongoDB via the
parametrized `store` fixture)."""

from __future__ import annotations

from datetime import date

from goalkeeper.models import Event, EventKind, Goal, Priority, Project, Status, Task


def test_goal_roundtrip(store):
    g = Goal(title="Job-ready in ML", priority=Priority.HIGH, horizon=date(2026, 12, 1))
    store.add_goal(g)
    loaded = store.get_goal(g.id)
    assert loaded is not None
    assert loaded.title == "Job-ready in ML"
    assert loaded.priority is Priority.HIGH
    assert loaded.horizon == date(2026, 12, 1)
    assert [x.id for x in store.list_goals()] == [g.id]


def test_project_filter_by_goal(store):
    g1, g2 = Goal(title="A"), Goal(title="B")
    store.add_goal(g1)
    store.add_goal(g2)
    p1 = store.add_project(Project(goal_id=g1.id, title="P1"))
    store.add_project(Project(goal_id=g2.id, title="P2"))
    only_g1 = store.list_projects(goal_id=g1.id)
    assert [p.id for p in only_g1] == [p1.id]
    assert len(store.list_projects()) == 2


def test_task_seq_autoincrement_and_lookup(store):
    p = store.add_project(Project(title="P"))
    t1 = store.add_task(Task(project_id=p.id, title="First"))
    t2 = store.add_task(Task(project_id=p.id, title="Second"))
    assert t1.seq == 1 and t2.seq == 2
    # lookup by id and by seq both resolve
    assert store.get_task(t1.id).title == "First"
    assert store.get_task(2).title == "Second"
    assert store.get_task("2").title == "Second"


def test_task_filters(store):
    p = store.add_project(Project(title="P"))
    a = store.add_task(Task(project_id=p.id, title="a"))
    store.add_task(Task(title="b"))  # no project
    a.status = Status.DONE
    store.update_task(a)
    assert {t.title for t in store.list_tasks(project_id=p.id)} == {"a"}
    assert {t.title for t in store.list_tasks(status="done")} == {"a"}
    assert {t.title for t in store.list_tasks(status="pending")} == {"b"}


def test_update_persists_changes(store):
    t = store.add_task(Task(title="x", priority=Priority.LOW))
    t.priority = Priority.HIGH
    t.tags = ["next"]
    store.update_task(t)
    reloaded = store.get_task(t.id)
    assert reloaded.priority is Priority.HIGH
    assert reloaded.tags == ["next"]


def test_delete(store):
    t = store.add_task(Task(title="gone"))
    store.delete_task(t.id)
    assert store.get_task(t.id) is None


def test_events_log_and_query(store):
    t = store.add_task(Task(title="x"))
    store.log_event(Event(task_id=t.id, kind=EventKind.CREATED, urgency_at=1.0, urgency_rank_at=1))
    store.log_event(Event(task_id=t.id, kind=EventKind.COMPLETED, urgency_at=2.0, urgency_rank_at=1))
    store.log_event(Event(task_id="other", kind=EventKind.CREATED))
    assert len(store.all_events()) == 3
    mine = store.events_for(t.id)
    assert [e.kind for e in mine] == [EventKind.CREATED, EventKind.COMPLETED]

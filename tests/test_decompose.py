"""Decompose + what-now tests. The LLM call (`reason`) is monkey-patched to a known draft so
the deterministic conversion / persist / ranking paths are what's actually tested."""

from __future__ import annotations

from datetime import date, timedelta

from goalkeeper.agents.schemas import (
    DraftPick,
    DraftPlan,
    DraftProject,
    DraftTask,
    WhatNowResult,
)
from goalkeeper.config import UrgencyConfig
from goalkeeper.models import Priority, Status

from goalkeeper.judgment import decompose, whatnow
from goalkeeper.service import Service

NOW = date(2026, 5, 27)


def _svc(store) -> Service:
    return Service(store=store, coeffs=UrgencyConfig())


def _plan() -> DraftPlan:
    return DraftPlan(projects=[
        DraftProject(title="Build portfolio", tasks=[
            DraftTask(title="Design schema", priority="high", due_offset_days="3",
                      estimate_minutes="120"),
            DraftTask(title="Implement", priority="medium", due_offset_days="10",
                      depends_on=["1"]),
            DraftTask(title="Write README", depends_on=["2"]),
        ]),
    ])


def test_persist_plan_creates_hierarchy(store):
    svc = _svc(store)
    goal = svc.add_goal("Job-ready", priority=Priority.HIGH)
    created = decompose.persist_plan(svc, goal, _plan(), now=NOW)
    assert len(created) == 1
    project, tasks = created[0]
    assert project.goal_id == goal.id
    assert [t.title for t in tasks] == ["Design schema", "Implement", "Write README"]
    # due offset applied
    assert tasks[0].due == NOW + timedelta(days=3)
    assert tasks[0].priority is Priority.HIGH


def test_persist_plan_wires_dependencies(store):
    svc = _svc(store)
    goal = svc.add_goal("Job-ready")
    _, tasks = decompose.persist_plan(svc, goal, _plan(), now=NOW)[0]
    design, implement, readme = tasks
    assert implement.depends == [design.id]   # "1" -> first task
    assert readme.depends == [implement.id]   # "2" -> second task
    # the dependency graph makes only the first task ready
    ready_ids = {t.id for t in svc.ready_tasks(NOW)}
    assert design.id in ready_ids
    assert implement.id not in ready_ids


def test_propose_uses_reason(monkeypatch, store):
    monkeypatch.setattr(decompose, "reason", lambda prompt, schema, **k: _plan())
    svc = _svc(store)
    goal = svc.add_goal("Job-ready")
    plan = decompose.propose(goal, now=NOW)
    assert plan.projects[0].tasks[0].title == "Design schema"


def test_whatnow_maps_refs_and_is_readonly(monkeypatch, store):
    svc = _svc(store)
    a = svc.add_task("a", priority=Priority.HIGH, now=NOW)
    b = svc.add_task("b", now=NOW)
    fake = WhatNowResult(summary="do a first",
                         shortlist=[DraftPick(ref=str(a.seq), reason="quick + high pri"),
                                    DraftPick(ref=str(b.seq), reason="then this")])
    monkeypatch.setattr(whatnow, "reason", lambda prompt, schema, **k: fake)
    ranked = whatnow.rank(svc.ready_tasks(NOW))
    assert [p.ref for p in ranked.shortlist] == [str(a.seq), str(b.seq)]
    # read-only: statuses unchanged
    assert svc.get_task(a.id).status is Status.PENDING
    assert svc.get_task(b.id).status is Status.PENDING

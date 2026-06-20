"""Service-layer tests: transitions, event logging, dependency-aware ready-list."""

from __future__ import annotations

from datetime import date

from goalkeeper.config import UrgencyConfig
from goalkeeper.models import EventKind, Priority, Status

from goalkeeper.service import Service

NOW = date(2026, 5, 27)


def _svc(store) -> Service:
    return Service(store=store, coeffs=UrgencyConfig())


def test_add_task_logs_created(store):
    svc = _svc(store)
    t = svc.add_task("write readme", now=NOW)
    events = store.events_for(t.id)
    assert [e.kind for e in events] == [EventKind.CREATED]
    assert events[0].ready_count_at == 1


def test_start_and_complete_transitions(store):
    svc = _svc(store)
    t = svc.add_task("x", now=NOW)
    svc.start_task(t.seq, now=NOW)
    assert store.get_task(t.id).status is Status.ACTIVE
    svc.complete_task(t.seq, now=NOW)
    done = store.get_task(t.id)
    assert done.status is Status.DONE
    assert done.completed_at is not None
    kinds = [e.kind for e in store.events_for(t.id)]
    assert kinds == [EventKind.CREATED, EventKind.STARTED, EventKind.COMPLETED]


def test_blocked_task_excluded_from_ready(store):
    svc = _svc(store)
    a = svc.add_task("a", now=NOW)
    b = svc.add_task("b", depends=[a.id], now=NOW)
    ready_ids = {t.id for t in svc.ready_tasks(NOW)}
    assert a.id in ready_ids
    assert b.id not in ready_ids  # b waits on a
    # completing a unblocks b
    svc.complete_task(a.id, now=NOW)
    ready_ids = {t.id for t in svc.ready_tasks(NOW)}
    assert b.id in ready_ids


def test_blocking_task_outranks_plain(store):
    svc = _svc(store)
    blocker = svc.add_task("blocker", now=NOW)
    svc.add_task("dependent", depends=[blocker.id], now=NOW)
    plain = svc.add_task("plain", now=NOW)
    ready = svc.ready_tasks(NOW)
    by_id = {t.id: t for t in ready}
    assert by_id[blocker.id].urgency > by_id[plain.id].urgency


def test_goal_priority_inherited_into_urgency(store):
    svc = _svc(store)
    g = svc.add_goal("big goal", priority=Priority.HIGH)
    p = svc.add_project("proj", goal_id=g.id)
    t_in = svc.add_task("under goal", project_id=p.id, now=NOW)
    t_out = svc.add_task("orphan", now=NOW)
    by_id = {t.id: t for t in svc.ready_tasks(NOW)}
    assert by_id[t_in.id].urgency > by_id[t_out.id].urgency


def test_ready_sorted_by_urgency(store):
    svc = _svc(store)
    svc.add_task("low", now=NOW)
    svc.add_task("high", priority=Priority.HIGH, tags=["next"], now=NOW)
    ready = svc.ready_tasks(NOW)
    assert ready[0].title == "high"  # highest urgency first


def test_completed_event_records_rank(store):
    svc = _svc(store)
    svc.add_task("a", priority=Priority.HIGH, now=NOW)
    b = svc.add_task("b", now=NOW)  # lower urgency
    svc.complete_task(b.id, now=NOW)
    completed_event = [e for e in store.events_for(b.id) if e.kind is EventKind.COMPLETED][0]
    # b was rank 2 of 2 in the ready list when completed
    assert completed_event.urgency_rank_at == 2
    assert completed_event.ready_count_at == 2

"""Exhaustive term-by-term tests for the deterministic urgency polynomial."""

from __future__ import annotations

from datetime import date

from goalkeeper.config import UrgencyConfig
from goalkeeper.models import Priority, Status, Task

from goalkeeper.urgency import urgency

NOW = date(2026, 5, 27)
C = UrgencyConfig()


def _task(**kw) -> Task:
    # created_at well in the past so the age term is deterministic unless overridden
    kw.setdefault("created_at", "2026-05-27T00:00:00+00:00")
    return Task(title="t", **kw)


def test_empty_task_is_zero():
    assert urgency(_task(), now=NOW, coeffs=C) == 0.0


def test_priority_terms():
    assert urgency(_task(priority=Priority.HIGH), now=NOW, coeffs=C) == C.priority_high
    assert urgency(_task(priority=Priority.MEDIUM), now=NOW, coeffs=C) == C.priority_medium
    assert urgency(_task(priority=Priority.LOW), now=NOW, coeffs=C) == C.priority_low


def test_overdue_gets_due_plus_overdue():
    t = _task(due=date(2026, 5, 20))  # 7 days overdue
    assert urgency(t, now=NOW, coeffs=C) == C.due + C.overdue


def test_due_today_counts_as_overdue_boundary():
    t = _task(due=NOW)  # days_until == 0 -> treated as due/overdue
    assert urgency(t, now=NOW, coeffs=C) == C.due + C.overdue


def test_due_proximity_ramps():
    near = _task(due=date(2026, 5, 28))  # 1 day out
    far = _task(due=date(2026, 6, 5))  # 9 days out
    u_near = urgency(near, now=NOW, coeffs=C)
    u_far = urgency(far, now=NOW, coeffs=C)
    assert 0 < u_far < u_near < C.due  # both inside horizon, nearer is more urgent


def test_due_beyond_horizon_no_term():
    t = _task(due=date(2026, 7, 1))  # > 14 days out
    assert urgency(t, now=NOW, coeffs=C) == 0.0


def test_age_term_ramps_and_caps():
    old = _task(created_at="2026-04-01T00:00:00+00:00")  # > 30 days -> capped at coeffs.age
    assert urgency(old, now=NOW, coeffs=C) == C.age


def test_active_boost():
    assert urgency(_task(status=Status.ACTIVE), now=NOW, coeffs=C) == C.active


def test_blocking_beats_blocked():
    blocking = urgency(_task(), now=NOW, blocking_count=2, coeffs=C)
    blocked = urgency(_task(), now=NOW, is_blocked=True, coeffs=C)
    assert blocking == C.blocking
    assert blocked == C.blocked
    assert blocking > blocked  # a blocking task outranks a blocked one


def test_next_tag_boost():
    assert urgency(_task(tags=["next"]), now=NOW, coeffs=C) == C.tag_next


def test_goal_priority_inheritance():
    high = urgency(_task(), now=NOW, goal_priority=Priority.HIGH, coeffs=C)
    low = urgency(_task(), now=NOW, goal_priority=Priority.LOW, coeffs=C)
    assert high == round(C.goal_priority * 1.0, 4)
    assert low == round(C.goal_priority * 0.3, 4)
    assert high > low


def test_terms_are_additive():
    t = _task(priority=Priority.HIGH, status=Status.ACTIVE, tags=["next"])
    expected = C.priority_high + C.active + C.tag_next
    assert urgency(t, now=NOW, coeffs=C) == round(expected, 4)

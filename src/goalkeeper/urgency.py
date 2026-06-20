"""Deterministic urgency scoring — a Taskwarrior-style polynomial.

`urgency()` is a pure function: a weighted sum of independent terms over a task plus the
small amount of graph/goal context the service layer resolves for it. No I/O, no LLM, so it
is fully reproducible and exhaustively unit-tested. `goalkeeper tune` only ever adjusts the
coefficients in `UrgencyConfig`; the shape of the formula here stays fixed.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime

from .config import UrgencyConfig
from .models import Priority, Status, Task

_PRIORITY_SCALE = {Priority.HIGH: 1.0, Priority.MEDIUM: 0.65, Priority.LOW: 0.3, Priority.NONE: 0.0}


def _priority_term(p: Priority, coeffs: UrgencyConfig) -> float:
    return {
        Priority.HIGH: coeffs.priority_high,
        Priority.MEDIUM: coeffs.priority_medium,
        Priority.LOW: coeffs.priority_low,
        Priority.NONE: 0.0,
    }[p]


def _created_date(task: Task) -> Date | None:
    try:
        return datetime.fromisoformat(task.created_at).date()
    except (ValueError, TypeError):
        return None


def urgency(
    task: Task,
    *,
    now: Date,
    blocking_count: int = 0,
    is_blocked: bool = False,
    goal_priority: Priority = Priority.NONE,
    coeffs: UrgencyConfig,
) -> float:
    """Compute a task's urgency.

    - `blocking_count`: number of not-done tasks that depend on this one (this one blocks them).
    - `is_blocked`: True if this task has an unfinished dependency.
    - `goal_priority`: priority of the task's owning goal (inherited fractionally).
    """
    score = 0.0

    # due-date proximity: ramps 0 -> 1 as `due` approaches over due_horizon_days; plus a flat
    # overdue boost once past due.
    if task.due is not None:
        days_until = (task.due - now).days
        if days_until <= 0:
            score += coeffs.due + coeffs.overdue
        elif days_until < coeffs.due_horizon_days:
            proximity = (coeffs.due_horizon_days - days_until) / coeffs.due_horizon_days
            score += coeffs.due * proximity

    # priority
    score += _priority_term(task.priority, coeffs)

    # age: older pending work nudges up
    created = _created_date(task)
    if created is not None and coeffs.age_horizon_days > 0:
        age_days = max(0, (now - created).days)
        score += coeffs.age * min(1.0, age_days / coeffs.age_horizon_days)

    # active (started but not done)
    if task.status is Status.ACTIVE:
        score += coeffs.active

    # dependency graph: blocking others raises urgency; being blocked lowers it
    if blocking_count > 0:
        score += coeffs.blocking
    if is_blocked:
        score += coeffs.blocked

    # special +next tag
    if "next" in task.tags:
        score += coeffs.tag_next

    # inherit a fraction of the parent goal's priority
    score += coeffs.goal_priority * _PRIORITY_SCALE[goal_priority]

    return round(score, 4)

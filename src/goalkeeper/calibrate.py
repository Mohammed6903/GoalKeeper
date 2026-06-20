"""Deterministic calibration: how well did urgency-rank predict the order you actually
completed tasks?

Signal: when you complete a task, `service` records its rank in the urgency-sorted ready list
at that moment (`urgency_rank_at` of `ready_count_at`). If urgency matched your behavior you'd
usually complete the rank-1 task. Completing low-ranked tasks first means the coefficients are
mis-weighted — which is exactly what `judgment/tune.py` then reasons about. No LLM here.
"""

from __future__ import annotations

from .models import EventKind
from .store import Store


def calibration(store: Store) -> dict:
    """Aggregate completion-vs-rank stats. `normalized_rank` is 0 when the top-ranked ready
    task was completed and 1 when the worst was; lower is better-calibrated."""
    completed = [
        e for e in store.all_events()
        if e.kind is EventKind.COMPLETED and e.urgency_rank_at and e.ready_count_at
    ]
    usable = [e for e in completed if e.ready_count_at and e.ready_count_at > 0]
    if not usable:
        return {"n": 0}

    top1 = sum(1 for e in usable if e.urgency_rank_at == 1)
    top3 = sum(1 for e in usable if e.urgency_rank_at <= 3)
    mean_rank = sum(e.urgency_rank_at for e in usable) / len(usable)
    norm = [
        (e.urgency_rank_at - 1) / (e.ready_count_at - 1)
        for e in usable if e.ready_count_at > 1
    ]
    mean_norm = sum(norm) / len(norm) if norm else 0.0

    # surprises: tasks completed from the bottom half of the ready list (concrete examples)
    surprises = []
    for e in usable:
        if e.ready_count_at > 1 and (e.urgency_rank_at - 1) / (e.ready_count_at - 1) > 0.5:
            task = store.get_task(e.task_id)
            surprises.append({
                "title": task.title if task else e.task_id,
                "rank": e.urgency_rank_at, "of": e.ready_count_at,
                "tags": task.tags if task else [],
                "priority": task.priority.value if task else None,
                "had_due": bool(task.due) if task else None,
            })
    return {
        "n": len(usable),
        "top1_rate": round(top1 / len(usable), 3),
        "top3_rate": round(top3 / len(usable), 3),
        "mean_rank": round(mean_rank, 2),
        "mean_normalized_rank": round(mean_norm, 3),
        "surprises": surprises[:10],
    }

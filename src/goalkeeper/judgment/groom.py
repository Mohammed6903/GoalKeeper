"""Backlog groomer: the LLM reviews open tasks and proposes concrete change-ops
(split / set-deadline / set-priority / add-tag / merge-duplicate / mark-stale). Each op is
rendered for review and only applied — deterministically, through `Service` — on confirm."""

from __future__ import annotations

import json
from datetime import date as Date

import typer
from rich.console import Console

from ..agents.reason import reason
from ..agents.schemas import DraftChangeOp, GroomResult, priority
from ..models import Status, Task
from ..service import Service

_PROMPT = """You are grooming a personal task backlog. Review the OPEN TASKS (JSON) and
propose concrete fixes. Only propose changes that clearly improve the backlog; it is fine to
return few or no ops.

Allowed ops (use the task "seq" for task_ref):
- "split": a task too big/vague to action. Provide `subtasks` (2-5 concrete titles). The
  original task will be replaced by these subtasks.
- "set_deadline": a task that clearly needs a due date. `value` = YYYY-MM-DD.
- "set_priority": `value` = high|medium|low|none.
- "add_tag": `value` = a single tag (e.g. "next" for the immediate next action).
- "merge_duplicate": two tasks are duplicates. `task_ref` = the one to remove,
  `merge_into` = the seq to keep.
- "mark_stale": a task that looks abandoned/irrelevant (will be tagged "stale" for review).

Always include a short `detail` explaining why.

TODAY: {today}
OPEN TASKS (JSON):
{tasks}
"""


def _serialize(tasks: list[Task]) -> str:
    rows = [
        {"seq": t.seq, "title": t.title, "description": t.description,
         "priority": t.priority.value, "due": t.due.isoformat() if t.due else None,
         "tags": t.tags, "status": t.status.value,
         "age_days": _age_days(t)}
        for t in tasks
    ]
    return json.dumps(rows, indent=2)


def _age_days(t: Task) -> int | None:
    from datetime import datetime

    try:
        return (Date.today() - datetime.fromisoformat(t.created_at).date()).days
    except (ValueError, TypeError):
        return None


def review(tasks: list[Task]) -> GroomResult:
    prompt = _PROMPT.format(today=Date.today().isoformat(), tasks=_serialize(tasks))
    return reason(prompt, GroomResult)


def describe(op: DraftChangeOp) -> str:
    base = f"[cyan]{op.op}[/cyan] #{op.task_ref}"
    if op.op == "split":
        base += " -> " + "; ".join(op.subtasks)
    elif op.op == "merge_duplicate":
        base += f" into #{op.merge_into}"
    elif op.value:
        base += f" = {op.value}"
    return base


def apply_op(svc: Service, op: DraftChangeOp, *, now: Date | None = None) -> str | None:
    """Apply a single op deterministically. Returns a result message, or None if it couldn't
    be applied (e.g. the referenced task no longer exists)."""
    t = svc.get_task(op.task_ref)
    if not t:
        return None
    if op.op == "split":
        subs = [s for s in op.subtasks if s.strip()]
        if not subs:
            return None
        for title in subs:
            svc.add_task(title, project_id=t.project_id, priority=t.priority, now=now)
        svc.delete_task(t.id)
        return f"Split #{t.seq} into {len(subs)} subtasks."
    if op.op == "set_deadline":
        try:
            t.due = Date.fromisoformat(op.value)
        except (ValueError, TypeError):
            return None
        svc.store.update_task(t)
        return f"Set #{t.seq} due {op.value}."
    if op.op == "set_priority":
        t.priority = priority(op.value)
        svc.store.update_task(t)
        return f"Set #{t.seq} priority {t.priority.value}."
    if op.op == "add_tag":
        tag = op.value.strip()
        if tag and tag not in t.tags:
            t.tags.append(tag)
            svc.store.update_task(t)
        return f"Tagged #{t.seq} '{tag}'."
    if op.op == "merge_duplicate":
        keep = svc.get_task(op.merge_into)
        if not keep or keep.id == t.id:
            return None
        svc.delete_task(t.id)
        return f"Merged #{t.seq} into #{keep.seq}."
    if op.op == "mark_stale":
        if "stale" not in t.tags:
            t.tags.append("stale")
            svc.store.update_task(t)
        return f"Flagged #{t.seq} as stale."
    return None


def apply_ops(svc: Service, ops: list[DraftChangeOp], *, now: Date | None = None) -> list[str]:
    results = []
    for op in ops:
        msg = apply_op(svc, op, now=now)
        if msg:
            results.append(msg)
    return results


def run_groom(svc: Service, console: Console) -> None:
    open_tasks = [t for t in svc.list_tasks() if t.status is not Status.DONE]
    if not open_tasks:
        console.print("[dim]No open tasks to groom.[/dim]")
        return
    with console.status("Asking Gemini to review the backlog…"):
        result = review(open_tasks)
    if not result.ops:
        console.print("[green]Backlog looks clean — no changes proposed.[/green]")
        return
    approved = []
    for op in result.ops:
        console.print(describe(op))
        if op.detail:
            console.print(f"   [dim]{op.detail}[/dim]")
        if typer.confirm("   Apply?", default=False):
            approved.append(op)
    for msg in apply_ops(svc, approved):
        console.print(f"[green]✓[/green] {msg}")
    if not approved:
        console.print("[dim]No changes applied.[/dim]")

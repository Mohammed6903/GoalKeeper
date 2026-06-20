"""Goal decomposition: turn a goal into a proposed projects+tasks plan (LLM), which the user
reviews before it is persisted (deterministic)."""

from __future__ import annotations

from datetime import date as Date
from datetime import timedelta

import typer
from rich.console import Console
from rich.tree import Tree

from ..agents.reason import reason
from ..agents.schemas import DraftPlan, as_int, priority
from ..models import Goal, Project, Task
from ..service import Service

_PROMPT = """You are a planning assistant. Break the GOAL below into a concrete set of
projects, each with actionable tasks, that would achieve it.

Rules:
- 1-4 projects; each with 2-8 small, concrete, verifiable tasks.
- Order tasks so prerequisites come first. Use `depends_on` with the 1-based task numbers
  (within the same project) that a task must wait on.
- `due_offset_days` is days from today; spread work realistically toward the horizon. Leave
  blank if no deadline matters.
- `priority` is one of high|medium|low|none. `estimate_minutes` is a rough effort guess.
- Be specific to THIS goal; do not invent unrelated work.

GOAL: {title}
DESCRIPTION: {description}
HORIZON: {horizon}
TODAY: {today}
"""


def propose(goal: Goal, *, now: Date | None = None) -> DraftPlan:
    now = now or Date.today()
    prompt = _PROMPT.format(
        title=goal.title, description=goal.description or "(none)",
        horizon=goal.horizon.isoformat() if goal.horizon else "(none)", today=now.isoformat())
    return reason(prompt, DraftPlan)


def _due(offset: str, now: Date) -> Date | None:
    days = as_int(offset)
    return now + timedelta(days=days) if days is not None else None


def persist_plan(svc: Service, goal: Goal, plan: DraftPlan,
                 *, now: Date | None = None) -> list[tuple[Project, list[Task]]]:
    """Deterministically create the proposed projects+tasks under `goal`. Resolves each
    project's intra-project `depends_on` (1-based task numbers) to real task ids."""
    now = now or Date.today()
    created: list[tuple[Project, list[Task]]] = []
    for dp in plan.projects:
        project = svc.add_project(dp.title, goal_id=goal.id, description=dp.description)
        local: list[Task] = []
        for dt in dp.tasks:
            local.append(svc.add_task(
                dt.title, project_id=project.id, priority=priority(dt.priority),
                due=_due(dt.due_offset_days, now), estimate_minutes=as_int(dt.estimate_minutes),
                tags=dt.tags, now=now))
        # second pass: wire dependencies by 1-based index within this project
        for dt, task in zip(dp.tasks, local):
            dep_ids = []
            for ref in dt.depends_on:
                idx = as_int(ref)
                if idx is not None and 1 <= idx <= len(local) and local[idx - 1].id != task.id:
                    dep_ids.append(local[idx - 1].id)
            if dep_ids:
                task.depends = dep_ids
                svc.store.update_task(task)
        created.append((project, local))
    return created


def _render(plan: DraftPlan, goal: Goal, console: Console) -> None:
    tree = Tree(f"[bold]{goal.title}[/bold]")
    for dp in plan.projects:
        pnode = tree.add(f"[cyan]{dp.title}[/cyan]")
        for i, dt in enumerate(dp.tasks, 1):
            bits = []
            if dt.priority and dt.priority != "none":
                bits.append(f"pri={dt.priority}")
            if dt.due_offset_days:
                bits.append(f"due+{dt.due_offset_days}d")
            if dt.depends_on:
                bits.append(f"after {','.join(dt.depends_on)}")
            meta = f"  [dim]{' · '.join(bits)}[/dim]" if bits else ""
            pnode.add(f"{i}. {dt.title}{meta}")
    console.print(tree)


def run_decompose(svc: Service, goal: Goal, console: Console) -> None:
    with console.status("Asking Gemini to break down the goal…"):
        plan = propose(goal)
    if not plan.projects:
        console.print("[yellow]The model proposed no projects.[/yellow]")
        return
    _render(plan, goal, console)
    n_tasks = sum(len(p.tasks) for p in plan.projects)
    if not typer.confirm(
            f"\nCreate {len(plan.projects)} project(s) and {n_tasks} task(s) under this goal?"):
        console.print("[dim]Discarded.[/dim]")
        return
    created = persist_plan(svc, goal, plan)
    console.print(f"[green]Created[/green] {len(created)} project(s); "
                  f"{sum(len(t) for _, t in created)} task(s).")

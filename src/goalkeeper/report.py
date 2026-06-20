"""Rich rendering for goals, projects, tasks, and the dashboard."""

from __future__ import annotations

from datetime import date as Date

from rich.console import Console
from rich.table import Table
from rich.tree import Tree

from .models import Goal, Priority, Project, Status, Task

_PRIORITY_STYLE = {
    Priority.HIGH: "[red]H[/red]",
    Priority.MEDIUM: "[yellow]M[/yellow]",
    Priority.LOW: "[blue]L[/blue]",
    Priority.NONE: "[dim]-[/dim]",
}
_STATUS_STYLE = {
    Status.PENDING: "[white]pending[/white]",
    Status.ACTIVE: "[green]active[/green]",
    Status.DONE: "[dim]done[/dim]",
}


def _due_cell(due: Date | None, now: Date | None = None) -> str:
    if due is None:
        return "[dim]-[/dim]"
    now = now or Date.today()
    days = (due - now).days
    if days < 0:
        return f"[red]{due.isoformat()} ({-days}d overdue)[/red]"
    if days == 0:
        return f"[red]{due.isoformat()} (today)[/red]"
    if days <= 3:
        return f"[yellow]{due.isoformat()} ({days}d)[/yellow]"
    return f"{due.isoformat()} ({days}d)"


def print_goals(goals: list[Goal], console: Console) -> None:
    if not goals:
        console.print("[dim]No goals yet. Add one with `goalkeeper goal add`.[/dim]")
        return
    table = Table(title="Goals")
    for col in ("ID", "Title", "Priority", "Horizon", "Status"):
        table.add_column(col, overflow="fold")
    for g in goals:
        table.add_row(g.id, g.title, _PRIORITY_STYLE[g.priority],
                      _due_cell(g.horizon), _STATUS_STYLE[g.status])
    console.print(table)


def print_projects(projects: list[Project], console: Console) -> None:
    if not projects:
        console.print("[dim]No projects.[/dim]")
        return
    table = Table(title="Projects")
    for col in ("ID", "Goal", "Title", "Status"):
        table.add_column(col, overflow="fold")
    for p in projects:
        table.add_row(p.id, p.goal_id or "[dim]-[/dim]", p.title, _STATUS_STYLE[p.status])
    console.print(table)


def print_tasks(tasks: list[Task], console: Console, *, title: str = "Tasks",
                now: Date | None = None, show_urgency: bool = True) -> None:
    if not tasks:
        console.print("[dim]No tasks.[/dim]")
        return
    table = Table(title=title)
    cols = ["#", "Title", "Pri", "Due", "Status", "Tags", "Deps"]
    if show_urgency:
        cols.insert(1, "Urg")
    for col in cols:
        table.add_column(col, overflow="fold")
    for t in tasks:
        row = [str(t.seq), t.title, _PRIORITY_STYLE[t.priority], _due_cell(t.due, now),
               _STATUS_STYLE[t.status], ",".join(t.tags) or "[dim]-[/dim]",
               str(len(t.depends)) if t.depends else "[dim]-[/dim]"]
        if show_urgency:
            row.insert(1, f"{t.urgency:.1f}")
        table.add_row(*row)
    console.print(table)


def print_dashboard(goals: list[Goal], projects: list[Project], tasks: list[Task],
                    ready: list[Task], console: Console) -> None:
    """Goal -> project -> open-task-count tree, plus the top of the ready list."""
    tree = Tree("[bold]GoalKeeper[/bold]")
    open_by_project: dict[str | None, int] = {}
    for t in tasks:
        if t.status is not Status.DONE:
            open_by_project[t.project_id] = open_by_project.get(t.project_id, 0) + 1
    projects_by_goal: dict[str | None, list[Project]] = {}
    for p in projects:
        projects_by_goal.setdefault(p.goal_id, []).append(p)

    def _add_projects(node, goal_id):
        for p in projects_by_goal.get(goal_id, []):
            n = open_by_project.get(p.id, 0)
            node.add(f"{p.title} [dim]({n} open)[/dim]  [dim]{p.id}[/dim]")

    for g in goals:
        gnode = tree.add(
            f"{_PRIORITY_STYLE[g.priority]} [bold]{g.title}[/bold]  [dim]{g.id}[/dim]")
        _add_projects(gnode, g.id)
    if projects_by_goal.get(None):
        onode = tree.add("[dim]Unassigned projects[/dim]")
        _add_projects(onode, None)
    console.print(tree)
    console.print()
    print_tasks(ready[:8], console, title="Top of ready list", show_urgency=True)

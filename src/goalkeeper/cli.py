"""GoalKeeper CLI — deterministic goal/project/task management plus four LLM judgment
commands (now, groom, tune, goal decompose)."""

from __future__ import annotations

import logging
from datetime import date as Date

import typer
from rich.console import Console

from . import report
from .config import load_settings
from .gemini import configure_vertex_env
from .models import Priority
from .service import Service
from .store import active_backend_name

app = typer.Typer(help="Goals -> projects -> tasks, with an LLM judgment layer.",
                  no_args_is_help=True)
goal_app = typer.Typer(help="Manage goals (top-level plans).", no_args_is_help=True)
project_app = typer.Typer(help="Manage projects (assigned to goals).", no_args_is_help=True)
task_app = typer.Typer(help="Manage tasks.", no_args_is_help=True)
config_app = typer.Typer(help="View settings.", no_args_is_help=True)
app.add_typer(goal_app, name="goal")
app.add_typer(project_app, name="project")
app.add_typer(task_app, name="task")
app.add_typer(config_app, name="config")

console = Console()


@app.callback()
def _setup(verbose: bool = typer.Option(False, "--verbose", "-v")):
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING)
    configure_vertex_env()


def _service() -> Service:
    return Service()


def _parse_date(s: str | None) -> Date | None:
    if not s:
        return None
    try:
        return Date.fromisoformat(s)
    except ValueError as e:
        raise typer.BadParameter(f"Invalid date '{s}'; use YYYY-MM-DD.") from e


def _csv(s: str | None) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


def _resolve_goal(svc: Service, ref: str):
    g = svc.get_goal(ref)
    if g:
        return g
    matches = [x for x in svc.list_goals() if x.id.startswith(ref)]
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_project(svc: Service, ref: str):
    p = svc.get_project(ref)
    if p:
        return p
    matches = [x for x in svc.list_projects() if x.id.startswith(ref)]
    if len(matches) == 1:
        return matches[0]
    return None


# ---- goal commands ---------------------------------------------------------------------
@goal_app.command("add")
def goal_add(title: str, description: str = typer.Option("", "--desc"),
             priority: Priority = typer.Option(Priority.NONE, "--priority", "-p"),
             horizon: str = typer.Option(None, "--horizon", help="Target date YYYY-MM-DD.")):
    """Create a goal."""
    g = _service().add_goal(title, description=description, priority=priority,
                            horizon=_parse_date(horizon))
    console.print(f"[green]Added goal[/green] {g.id}  {g.title}")


@goal_app.command("list")
def goal_list():
    """List all goals."""
    report.print_goals(_service().list_goals(), console)


@goal_app.command("show")
def goal_show(goal_ref: str):
    """Show a goal with its projects."""
    svc = _service()
    g = _resolve_goal(svc, goal_ref)
    if not g:
        console.print(f"[red]No goal matching '{goal_ref}'.[/red]")
        raise typer.Exit(1)
    report.print_goals([g], console)
    report.print_projects(svc.list_projects(goal_id=g.id), console)


@goal_app.command("done")
def goal_done(goal_ref: str):
    """Mark a goal achieved."""
    svc = _service()
    g = _resolve_goal(svc, goal_ref)
    if not g:
        console.print(f"[red]No goal matching '{goal_ref}'.[/red]")
        raise typer.Exit(1)
    svc.complete_goal(g.id)
    console.print(f"[dim]Goal {g.id} marked done.[/dim]")


@goal_app.command("rm")
def goal_rm(goal_ref: str):
    """Delete a goal."""
    svc = _service()
    g = _resolve_goal(svc, goal_ref)
    if not g:
        console.print(f"[red]No goal matching '{goal_ref}'.[/red]")
        raise typer.Exit(1)
    svc.delete_goal(g.id)
    console.print(f"[dim]Deleted goal {g.id}.[/dim]")


@goal_app.command("decompose")
def goal_decompose(goal_ref: str):
    """Use the LLM to propose projects + tasks for a goal; review before saving."""
    from .judgment.decompose import run_decompose

    svc = _service()
    g = _resolve_goal(svc, goal_ref)
    if not g:
        console.print(f"[red]No goal matching '{goal_ref}'.[/red]")
        raise typer.Exit(1)
    run_decompose(svc, g, console)


# ---- project commands ------------------------------------------------------------------
@project_app.command("add")
def project_add(title: str, goal: str = typer.Option(None, "--goal", help="Goal id."),
                description: str = typer.Option("", "--desc")):
    """Create a project, optionally under a goal."""
    svc = _service()
    goal_id = None
    if goal:
        g = _resolve_goal(svc, goal)
        if not g:
            console.print(f"[red]No goal matching '{goal}'.[/red]")
            raise typer.Exit(1)
        goal_id = g.id
    p = svc.add_project(title, goal_id=goal_id, description=description)
    console.print(f"[green]Added project[/green] {p.id}  {p.title}")


@project_app.command("list")
def project_list(goal: str = typer.Option(None, "--goal", help="Filter by goal id.")):
    """List projects."""
    svc = _service()
    goal_id = _resolve_goal(svc, goal).id if goal and _resolve_goal(svc, goal) else None
    report.print_projects(svc.list_projects(goal_id=goal_id), console)


@project_app.command("show")
def project_show(project_ref: str):
    """Show a project with its tasks."""
    svc = _service()
    p = _resolve_project(svc, project_ref)
    if not p:
        console.print(f"[red]No project matching '{project_ref}'.[/red]")
        raise typer.Exit(1)
    report.print_projects([p], console)
    scored = {t.id: t for t in svc.score()}
    tasks = [scored.get(t.id, t) for t in svc.list_tasks(project_id=p.id)]
    report.print_tasks(tasks, console)


@project_app.command("done")
def project_done(project_ref: str):
    """Mark a project complete."""
    svc = _service()
    p = _resolve_project(svc, project_ref)
    if not p:
        console.print(f"[red]No project matching '{project_ref}'.[/red]")
        raise typer.Exit(1)
    svc.complete_project(p.id)
    console.print(f"[dim]Project {p.id} marked done.[/dim]")


@project_app.command("rm")
def project_rm(project_ref: str):
    """Delete a project."""
    svc = _service()
    p = _resolve_project(svc, project_ref)
    if not p:
        console.print(f"[red]No project matching '{project_ref}'.[/red]")
        raise typer.Exit(1)
    svc.delete_project(p.id)
    console.print(f"[dim]Deleted project {p.id}.[/dim]")


# ---- task commands ---------------------------------------------------------------------
@task_app.command("add")
def task_add(title: str, project: str = typer.Option(None, "--project", help="Project id."),
             priority: Priority = typer.Option(Priority.NONE, "--priority", "-p"),
             due: str = typer.Option(None, "--due", help="Due date YYYY-MM-DD."),
             estimate: int = typer.Option(None, "--estimate", help="Estimate in minutes."),
             tags: str = typer.Option(None, "--tags", help="Comma-separated tags."),
             depends: str = typer.Option(None, "--depends",
                                         help="Comma-separated task seqs/ids this waits on.")):
    """Create a task."""
    svc = _service()
    project_id = None
    if project:
        p = _resolve_project(svc, project)
        if not p:
            console.print(f"[red]No project matching '{project}'.[/red]")
            raise typer.Exit(1)
        project_id = p.id
    dep_ids = []
    for ref in _csv(depends):
        dt = svc.get_task(ref)
        if not dt:
            console.print(f"[red]No task matching dependency '{ref}'.[/red]")
            raise typer.Exit(1)
        dep_ids.append(dt.id)
    t = svc.add_task(title, project_id=project_id, priority=priority, due=_parse_date(due),
                     estimate_minutes=estimate, tags=_csv(tags), depends=dep_ids)
    console.print(f"[green]Added task[/green] #{t.seq}  {t.title}")


@task_app.command("list")
def task_list(project: str = typer.Option(None, "--project"),
              status: str = typer.Option(None, "--status", help="pending|active|done")):
    """List tasks (with computed urgency)."""
    svc = _service()
    project_id = _resolve_project(svc, project).id if project and _resolve_project(svc, project) else None
    scored = {t.id: t for t in svc.score()}
    tasks = [scored.get(t.id, t) for t in svc.list_tasks(project_id=project_id, status=status)]
    report.print_tasks(tasks, console)


@task_app.command("ready")
def task_ready():
    """List unblocked tasks, urgency-sorted."""
    report.print_tasks(_service().ready_tasks(), console, title="Ready")


@task_app.command("start")
def task_start(seq: str):
    """Mark a task active."""
    if not _service().start_task(seq):
        console.print(f"[red]No task #{seq}.[/red]")
        raise typer.Exit(1)
    console.print(f"[green]Started[/green] #{seq}")


@task_app.command("done")
def task_done(seq: str):
    """Complete a task."""
    if not _service().complete_task(seq):
        console.print(f"[red]No task #{seq}.[/red]")
        raise typer.Exit(1)
    console.print(f"[dim]Completed #{seq}.[/dim]")


@task_app.command("modify")
def task_modify(seq: str, title: str = typer.Option(None, "--title"),
                priority: Priority = typer.Option(None, "--priority", "-p"),
                due: str = typer.Option(None, "--due"),
                tags: str = typer.Option(None, "--tags")):
    """Modify task fields."""
    svc = _service()
    t = svc.get_task(seq)
    if not t:
        console.print(f"[red]No task #{seq}.[/red]")
        raise typer.Exit(1)
    if title is not None:
        t.title = title
    if priority is not None:
        t.priority = priority
    if due is not None:
        t.due = _parse_date(due)
    if tags is not None:
        t.tags = _csv(tags)
    svc.modify_task(t)
    console.print(f"[green]Modified[/green] #{seq}")


@task_app.command("rm")
def task_rm(seq: str):
    """Delete a task."""
    svc = _service()
    t = svc.get_task(seq)
    if not t:
        console.print(f"[red]No task #{seq}.[/red]")
        raise typer.Exit(1)
    svc.delete_task(t.id)
    console.print(f"[dim]Deleted #{seq}.[/dim]")


# ---- top-level commands ----------------------------------------------------------------
@app.command()
def dashboard():
    """Goals -> projects tree plus the top of the ready list."""
    svc = _service()
    report.print_dashboard(svc.list_goals(), svc.list_projects(), svc.list_tasks(),
                           svc.ready_tasks(), console)


@app.command()
def now(time_available: int = typer.Option(None, "--minutes",
                                           help="Minutes you have available right now."),
        energy: str = typer.Option(None, "--energy", help="low|medium|high")):
    """LLM-ranked shortlist of what to work on now (read-only)."""
    from .judgment.whatnow import run_whatnow

    run_whatnow(_service(), console, time_available=time_available, energy=energy)


@app.command()
def groom():
    """LLM backlog review: flags stale/vague/duplicate tasks as reviewable changes."""
    from .judgment.groom import run_groom

    run_groom(_service(), console)


@app.command()
def tune():
    """Calibrate urgency against your real completion order; propose coefficient updates."""
    from .judgment.tune import run_tune

    run_tune(_service(), console)


@config_app.command("view")
def config_view():
    """Show the active settings and storage backend."""
    s = load_settings()
    console.print(f"[bold]Backend:[/bold] {active_backend_name()}")
    console.print(f"[bold]Vertex:[/bold] {s.vertex.project} / {s.vertex.location} / {s.vertex.model}")
    console.print("[bold]Urgency coefficients:[/bold]")
    for k, v in s.urgency.model_dump().items():
        console.print(f"  {k}: {v}")


if __name__ == "__main__":
    app()

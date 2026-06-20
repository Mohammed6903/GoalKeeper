"""Smart "what now": the LLM reads the content of ready tasks (+ optional context) and
returns an ordered shortlist with reasoning. Read-only — it never mutates state."""

from __future__ import annotations

import json

from rich.console import Console

from ..agents.reason import reason
from ..agents.schemas import WhatNowResult
from ..models import Task
from ..service import Service

_PROMPT = """You help decide what to work on RIGHT NOW. Below is the ready-to-work task list
(already filtered to unblocked tasks, with a deterministic urgency score). Pick a short,
ordered shortlist (typically 2-4 tasks) of what to do now and briefly say why for each.

Consider task CONTENT, not just the urgency number: quick unblockers that free up other work,
deadlines, and the user's stated context. You may reorder relative to urgency when the content
justifies it, but don't ignore imminent deadlines.

Refer to tasks by their "seq". Only choose from the seqs provided.

CONTEXT: {context}
READY TASKS (JSON):
{tasks}
"""


def _serialize(tasks: list[Task]) -> str:
    rows = [
        {"seq": t.seq, "title": t.title, "urgency": t.urgency,
         "due": t.due.isoformat() if t.due else None, "priority": t.priority.value,
         "estimate_minutes": t.estimate_minutes, "tags": t.tags}
        for t in tasks
    ]
    return json.dumps(rows, indent=2)


def rank(tasks: list[Task], *, context: str = "") -> WhatNowResult:
    prompt = _PROMPT.format(context=context or "(none given)", tasks=_serialize(tasks))
    return reason(prompt, WhatNowResult, use_fast=True)


def run_whatnow(svc: Service, console: Console, *, time_available: int | None = None,
                energy: str | None = None) -> None:
    ready = svc.ready_tasks()
    if not ready:
        console.print("[dim]Nothing ready — add tasks or unblock existing ones.[/dim]")
        return
    ctx_bits = []
    if time_available:
        ctx_bits.append(f"{time_available} minutes available")
    if energy:
        ctx_bits.append(f"energy: {energy}")
    with console.status("Asking Gemini what to focus on…"):
        result = rank(ready, context="; ".join(ctx_bits))
    by_seq = {str(t.seq): t for t in ready}
    if result.summary:
        console.print(f"[bold]{result.summary}[/bold]\n")
    shown = 0
    for pick in result.shortlist:
        t = by_seq.get(str(pick.ref).strip())
        if not t:
            continue
        shown += 1
        console.print(f"[green]{shown}.[/green] #{t.seq} [bold]{t.title}[/bold]  "
                      f"[dim](urg {t.urgency:.1f})[/dim]")
        if pick.reason:
            console.print(f"   [dim]{pick.reason}[/dim]")
    if not shown:
        console.print("[yellow]No actionable shortlist returned.[/yellow]")

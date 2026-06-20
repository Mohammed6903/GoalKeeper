"""Urgency auto-tuning: feed the deterministic calibration summary + current coefficients to
the LLM, which proposes coefficient deltas to better match how the user actually works. The
user reviews; on confirm the deltas are validated and written back to settings.yaml."""

from __future__ import annotations

import json

import typer
from rich.console import Console

from ..agents.reason import reason
from ..agents.schemas import DraftCoeffDelta, TuneResult, num
from ..calibrate import calibration
from ..config import UrgencyConfig, load_settings, save_urgency
from ..service import Service

_MIN_SAMPLES = 5

_PROMPT = """You tune the coefficients of a task-urgency formula so its ranking better matches
how the user ACTUALLY completes work. Urgency = weighted sum of terms; higher coefficient =
that factor matters more.

Calibration (from real completions):
- mean_normalized_rank is 0 if the user always completes the top-ranked ready task and 1 if
  they always complete the lowest-ranked. Lower = better calibrated. If it is high, the
  current weights disagree with behavior — adjust coefficients toward the factors that the
  "surprises" (tasks completed despite low rank) have in common.

Propose conservative deltas (change only a few coefficients, by modest amounts; keep values
non-negative except `blocked` which is negative). Only output coefficients you want to change.

CURRENT COEFFICIENTS (JSON):
{coeffs}

CALIBRATION (JSON):
{calib}
"""

_FIELDS = set(UrgencyConfig.model_fields.keys())


def propose(coeffs: UrgencyConfig, calib: dict) -> TuneResult:
    prompt = _PROMPT.format(coeffs=json.dumps(coeffs.model_dump(), indent=2),
                            calib=json.dumps(calib, indent=2))
    return reason(prompt, TuneResult)


def apply_deltas(coeffs: UrgencyConfig, deltas: list[DraftCoeffDelta]) -> UrgencyConfig:
    """Deterministically fold valid deltas into the coefficients. Unknown field names and
    non-numeric values are ignored, so a malformed model response can't corrupt config."""
    data = coeffs.model_dump()
    for d in deltas:
        if d.name in _FIELDS:
            v = num(d.new_value)
            if v is not None:
                data[d.name] = v
    return UrgencyConfig(**data)


def run_tune(svc: Service, console: Console) -> None:
    calib = calibration(svc.store)
    if calib.get("n", 0) < _MIN_SAMPLES:
        console.print(f"[yellow]Need at least {_MIN_SAMPLES} completed tasks to tune "
                      f"(have {calib.get('n', 0)}). Complete more tasks first.[/yellow]")
        return
    console.print(f"[bold]Calibration:[/bold] {calib['n']} completions · "
                  f"top1 {calib['top1_rate']:.0%} · top3 {calib['top3_rate']:.0%} · "
                  f"mean normalized rank {calib['mean_normalized_rank']:.2f} "
                  f"[dim](0=perfect, 1=worst)[/dim]")
    current = load_settings().urgency
    with console.status("Asking Gemini to propose coefficient adjustments…"):
        result = propose(current, calib)
    valid = [d for d in result.deltas if d.name in _FIELDS and num(d.new_value) is not None]
    if not valid:
        console.print("[green]No coefficient changes proposed.[/green]")
        return
    if result.summary:
        console.print(f"\n{result.summary}\n")
    for d in valid:
        console.print(f"  [cyan]{d.name}[/cyan]: {getattr(current, d.name)} -> {num(d.new_value)}"
                      + (f"  [dim]{d.reason}[/dim]" if d.reason else ""))
    if not typer.confirm("\nApply these coefficient changes to settings.yaml?", default=False):
        console.print("[dim]Left coefficients unchanged.[/dim]")
        return
    save_urgency(apply_deltas(current, valid))
    console.print("[green]Updated urgency coefficients.[/green]")

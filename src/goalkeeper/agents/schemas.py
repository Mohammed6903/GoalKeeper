"""LLM-facing draft schemas + converters.

Gemini's structured-output mode is happiest with flat, explicit fields: it stumbles on
free-form dicts and optional unions, and is unreliable with numeric types. So every value the
model produces is a plain string/bool/list here, and the converters below coerce them into the
clean domain types — the same pattern proven in APITestingAgent. These schemas constrain the
model's output; `models.py` holds the real storage shapes.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..models import Priority


# ---- numeric / enum coercion -----------------------------------------------------------
def num(s: str) -> float | None:
    try:
        return float(s) if str(s).strip() != "" else None
    except (ValueError, TypeError):
        return None


def as_int(s: str) -> int | None:
    v = num(s)
    return int(v) if v is not None else None


def priority(s: str) -> Priority:
    try:
        return Priority(str(s).strip().lower())
    except ValueError:
        return Priority.NONE


# ---- decompose -------------------------------------------------------------------------
class DraftTask(BaseModel):
    title: str
    description: str = ""
    priority: str = "none"  # high|medium|low|none
    due_offset_days: str = ""  # days from today; "" = no due date
    estimate_minutes: str = ""
    tags: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)  # 1-based task numbers within this project


class DraftProject(BaseModel):
    title: str
    description: str = ""
    tasks: list[DraftTask] = Field(default_factory=list)


class DraftPlan(BaseModel):
    projects: list[DraftProject] = Field(default_factory=list)


# ---- what-now --------------------------------------------------------------------------
class DraftPick(BaseModel):
    ref: str  # the task seq we showed the model
    reason: str = ""


class WhatNowResult(BaseModel):
    summary: str = ""
    shortlist: list[DraftPick] = Field(default_factory=list)


# ---- groom -----------------------------------------------------------------------------
class DraftChangeOp(BaseModel):
    op: str  # split | set_deadline | set_priority | add_tag | merge_duplicate | mark_stale
    task_ref: str  # task seq the op targets
    detail: str = ""  # human explanation of why
    value: str = ""  # new deadline (YYYY-MM-DD) / priority / tag, depending on op
    subtasks: list[str] = Field(default_factory=list)  # for split
    merge_into: str = ""  # for merge_duplicate: the seq to keep


class GroomResult(BaseModel):
    ops: list[DraftChangeOp] = Field(default_factory=list)


# ---- tune ------------------------------------------------------------------------------
class DraftCoeffDelta(BaseModel):
    name: str  # an UrgencyConfig field name
    new_value: str  # proposed value (string number)
    reason: str = ""


class TuneResult(BaseModel):
    summary: str = ""
    deltas: list[DraftCoeffDelta] = Field(default_factory=list)

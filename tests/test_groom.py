"""Groom change-op application tests (deterministic apply path; LLM not involved)."""

from __future__ import annotations

from datetime import date

from goalkeeper.agents.schemas import DraftChangeOp
from goalkeeper.config import UrgencyConfig
from goalkeeper.models import Priority

from goalkeeper.judgment import groom
from goalkeeper.service import Service

NOW = date(2026, 5, 27)


def _svc(store) -> Service:
    return Service(store=store, coeffs=UrgencyConfig())


def test_set_deadline_and_priority(store):
    svc = _svc(store)
    t = svc.add_task("x", now=NOW)
    groom.apply_ops(svc, [
        DraftChangeOp(op="set_deadline", task_ref=str(t.seq), value="2026-06-01"),
        DraftChangeOp(op="set_priority", task_ref=str(t.seq), value="high"),
    ], now=NOW)
    reloaded = svc.get_task(t.id)
    assert reloaded.due == date(2026, 6, 1)
    assert reloaded.priority is Priority.HIGH


def test_add_tag_and_mark_stale(store):
    svc = _svc(store)
    t = svc.add_task("x", now=NOW)
    groom.apply_ops(svc, [
        DraftChangeOp(op="add_tag", task_ref=str(t.seq), value="next"),
        DraftChangeOp(op="mark_stale", task_ref=str(t.seq)),
    ], now=NOW)
    tags = svc.get_task(t.id).tags
    assert "next" in tags and "stale" in tags


def test_split_replaces_with_subtasks(store):
    svc = _svc(store)
    big = svc.add_task("Do the thing", priority=Priority.MEDIUM, now=NOW)
    groom.apply_ops(svc, [
        DraftChangeOp(op="split", task_ref=str(big.seq),
                      subtasks=["step one", "step two"]),
    ], now=NOW)
    assert svc.get_task(big.id) is None  # original removed
    titles = {t.title for t in svc.list_tasks()}
    assert {"step one", "step two"} <= titles


def test_merge_duplicate_removes_dup(store):
    svc = _svc(store)
    keep = svc.add_task("Write report", now=NOW)
    dup = svc.add_task("write the report", now=NOW)
    groom.apply_ops(svc, [
        DraftChangeOp(op="merge_duplicate", task_ref=str(dup.seq), merge_into=str(keep.seq)),
    ], now=NOW)
    assert svc.get_task(dup.id) is None
    assert svc.get_task(keep.id) is not None


def test_invalid_ref_is_noop(store):
    svc = _svc(store)
    results = groom.apply_ops(svc, [
        DraftChangeOp(op="set_priority", task_ref="999", value="high"),
    ], now=NOW)
    assert results == []


def test_review_uses_reason(monkeypatch, store):
    from goalkeeper.agents.schemas import GroomResult

    svc = _svc(store)
    svc.add_task("x", now=NOW)
    fake = GroomResult(ops=[DraftChangeOp(op="add_tag", task_ref="1", value="next")])
    monkeypatch.setattr(groom, "reason", lambda prompt, schema, **k: fake)
    result = groom.review(svc.list_tasks())
    assert result.ops[0].value == "next"

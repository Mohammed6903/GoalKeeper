"""Calibration metrics + tune apply-delta tests (deterministic; LLM not involved)."""

from __future__ import annotations

from datetime import date

from goalkeeper.agents.schemas import DraftCoeffDelta
from goalkeeper.config import UrgencyConfig
from goalkeeper.models import Priority

from goalkeeper.calibrate import calibration
from goalkeeper.judgment import tune
from goalkeeper.service import Service

NOW = date(2026, 5, 27)


def _svc(store) -> Service:
    return Service(store=store, coeffs=UrgencyConfig())


def test_calibration_empty(store):
    assert calibration(store) == {"n": 0}


def test_calibration_well_calibrated_when_top_completed(store):
    svc = _svc(store)
    # always complete the single ready task (rank 1 of 1) -> perfect calibration
    for i in range(5):
        t = svc.add_task(f"t{i}", priority=Priority.HIGH, now=NOW)
        svc.complete_task(t.id, now=NOW)
    c = calibration(store)
    assert c["n"] == 5
    assert c["top1_rate"] == 1.0
    assert c["mean_normalized_rank"] == 0.0


def test_calibration_detects_bottom_completion(store):
    svc = _svc(store)
    high = svc.add_task("urgent", priority=Priority.HIGH, tags=["next"], now=NOW)  # rank 1
    low = svc.add_task("meh", now=NOW)  # rank 2 of 2
    # user perversely completes the low-urgency task first
    svc.complete_task(low.id, now=NOW)
    c = calibration(store)
    assert c["n"] == 1
    assert c["mean_normalized_rank"] == 1.0  # completed the worst-ranked ready task
    assert c["surprises"][0]["title"] == "meh"
    assert high.id  # silence lint; high stays open


def test_apply_deltas_validates_fields_and_numbers():
    coeffs = UrgencyConfig()
    out = tune.apply_deltas(coeffs, [
        DraftCoeffDelta(name="tag_next", new_value="12"),       # valid
        DraftCoeffDelta(name="bogus_field", new_value="5"),     # ignored: unknown
        DraftCoeffDelta(name="due", new_value="not-a-number"),  # ignored: non-numeric
    ])
    assert out.tag_next == 12.0
    assert out.due == coeffs.due  # unchanged


def test_propose_uses_reason(monkeypatch, store):
    from goalkeeper.agents.schemas import TuneResult

    fake = TuneResult(summary="bump next", deltas=[DraftCoeffDelta(name="tag_next", new_value="10")])
    monkeypatch.setattr(tune, "reason", lambda prompt, schema, **k: fake)
    result = tune.propose(UrgencyConfig(), {"n": 9})
    assert result.deltas[0].name == "tag_next"

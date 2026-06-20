# GoalKeeper

A command-line **Goals → Projects → Tasks** productivity manager with a deterministic,
Taskwarrior-style urgency engine and an optional **LLM judgment layer** (Vertex AI Gemini).

The core is a pure, fully-tested scoring/scheduling engine; the LLM sits *on top* as an
advisory layer that proposes — it never silently mutates your data.

---

## Why it exists

Most task managers either rank work with a rigid manual priority field or hand everything
to an LLM black box. GoalKeeper does neither:

- A **reproducible urgency polynomial** decides what's important (due-date proximity,
  priority, age, dependency pressure, goal inheritance) — no I/O, no LLM, exhaustively unit-tested.
- An **LLM layer** adds the judgment calls a formula can't: *what should I do right now*,
  *is my backlog rotting*, *break this goal into a plan*, and *recalibrate my urgency weights
  from how I actually work*.

---

## Install

```bash
git clone https://github.com/Mohammed6903/GoalKeeper.git
cd GoalKeeper
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Storage works offline out of the box (**SQLite**). Set `MONGODB_URI` to use MongoDB instead.
The LLM commands (`now`, `groom`, `tune`, `goal decompose`) need Vertex AI access:

```bash
gcloud auth application-default login          # or set GOOGLE_CLOUD_PROJECT
# configure project/location/model in config/settings.yaml
```

---

## Usage

```bash
# Build the hierarchy
goalkeeper goal add "Land an Applied-AI role" --priority high --horizon 2026-09-01
goalkeeper project add "DSA prep" --goal <goal-id>
goalkeeper task add "Graphs: Number of Islands" --project <project-id> \
    --priority medium --due 2026-07-01 --estimate 35 --tags dsa,solve --depends 4

# Drive your day
goalkeeper task ready                       # unblocked tasks, urgency-sorted
goalkeeper now --minutes 120 --energy high  # LLM shortlist of what to do now
goalkeeper task start 12 && goalkeeper task done 12
goalkeeper dashboard                        # goals → projects tree + ready list

# Weekly hygiene
goalkeeper groom                            # LLM flags stale / vague / duplicate tasks
goalkeeper tune                             # recalibrate urgency weights to your real pace
goalkeeper goal decompose <goal-id>         # LLM proposes projects + tasks (review before save)
```

---

## How urgency works

`urgency()` is a pure function — a weighted sum of independent terms over a task plus the
small amount of graph/goal context the service layer resolves:

| Term | Effect |
|------|--------|
| **Due proximity** | ramps 0→1 over a horizon, plus a flat overdue boost |
| **Priority** | high / medium / low weights |
| **Age** | older pending work nudges up (nothing rots silently) |
| **Active** | started-but-not-done boost |
| **Blocking / blocked** | tasks that gate others rise; tasks waiting on deps sink |
| **`next` tag** | a manual "do this" boost |
| **Goal priority** | a fraction inherited from the parent goal |

`goalkeeper tune` only ever adjusts these **coefficients** (persisted to `config/settings.yaml`)
by comparing each task's predicted rank against the order tasks were *actually* completed —
the formula's shape stays fixed and reproducible.

---

## Architecture

```
cli.py              Typer CLI (deterministic commands + 4 LLM commands)
service.py          Orchestration: dependency graph, ready-list, event logging
urgency.py          Pure scoring polynomial (no I/O, no LLM)
models.py           Goal / Project / Task / Event (pydantic)
config.py           settings.yaml loading + urgency coefficients
store/              Pluggable persistence (SQLite default, MongoDB optional)
judgment/           LLM commands: whatnow, groom, tune, decompose
agents/             LLM-facing draft schemas + reasoning helpers
gemini.py           Vertex AI / Gemini client setup
```

**Design principle:** the deterministic core never depends on the LLM. Every LLM output is a
*reviewable proposal*, and `tune` is the only path that changes scoring — and only its weights.
An append-only event log captures each task's urgency rank at create/start/complete, which is
the raw signal `tune` learns from.

---

## Development

```bash
pytest            # run the test suite
ruff check .      # lint
```

## License

MIT — see [LICENSE](LICENSE).

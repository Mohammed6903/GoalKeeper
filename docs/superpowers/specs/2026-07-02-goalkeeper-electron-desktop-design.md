# GoalKeeper Desktop — Design Spec

**Date:** 2026-07-02
**Status:** Draft for review
**Goal:** Turn the GoalKeeper Python CLI into a self-contained, good-looking desktop app that runs by double-click on **Ubuntu 26** and **Windows 11**, with no separately-run server.

---

## 1. Summary

GoalKeeper today is a pure-Python CLI: a Goals → Projects → Tasks manager with a deterministic
urgency engine (`urgency.py`), orchestration (`service.py`), pluggable storage (SQLite + MongoDB),
and an advisory Gemini judgment layer (`now`, `groom`, `tune`, `goal decompose`). There is no GUI.

This project reimplements the core in **TypeScript** and ships it inside a single **Electron**
application — one runtime, no bundled Python, no manual server start. The existing engine is small,
pure, and fully unit-tested, so the port is guarded by porting the test suite first and proving
behavioral parity.

### Decision: TypeScript rewrite (not a Python sidecar)

Chosen over bundling PyInstaller-frozen Python because:
- **Self-contained + cross-platform packaging is dramatically simpler** with a single Node/Chromium
  runtime. PyInstaller cannot cross-compile, so the Windows installer would otherwise require a
  Windows build host.
- The core is a **pure polynomial + small orchestration layer** — cheap to port.
- **Tests port too** (pytest → vitest) and become the oracle that proves the TS behaves identically.
- Google ships an official JS SDK (`@google/genai`), so the LLM layer ports cleanly.

**Non-goals (YAGNI):** MongoDB backend (single-user desktop uses local SQLite only); multi-user;
cloud sync; mobile. The Rich/terminal renderer (`report.py`) is replaced wholesale by the GUI.

---

## 2. Architecture

Standard Electron three-process split, built with **electron-vite** and packaged with
**electron-builder**.

```
┌─────────────────────────── Electron App ───────────────────────────┐
│  Renderer (React + TS)          Preload (contextBridge)   Main (Node)│
│  ┌──────────────────┐   typed   ┌───────────────┐   IPC  ┌─────────┐ │
│  │ UI: sidebar,     │  window.  │ exposes safe  │ ─────► │ Engine  │ │
│  │ dashboard, lists,│◄─ gk API ─│ gk.* methods  │        │ (ported │ │
│  │ board, panels    │           └───────────────┘        │  core)  │ │
│  │ TanStack Query   │                                    │  + LLM  │ │
│  └──────────────────┘                                    └────┬────┘ │
│                                                               │      │
│                                              better-sqlite3 ──┘      │
│                                              (userData/goalkeeper.db)│
└─────────────────────────────────────────────────────────────────────┘
```

- **Main process** owns the engine and the database. The DB lives at
  `app.getPath('userData')/goalkeeper.db` (per-OS user data dir), created on first run.
- **Preload** exposes a typed, minimal `window.gk` surface via `contextBridge`
  (`contextIsolation: true`, `nodeIntegration: false`). No direct DB access from the renderer.
- **Renderer** is React; it calls `window.gk.*`, which round-trips to main over `ipcMain.handle`
  channels. All payloads validated with zod on the main side.

### Module layout (target)

```
goalkeeper-desktop/
├─ electron/
│  ├─ main.ts              # app lifecycle, window, IPC registration
│  ├─ preload.ts           # contextBridge → window.gk (typed)
│  └─ ipc.ts               # channel handlers → core methods
├─ core/                   # the ported engine (no Electron imports; unit-testable in isolation)
│  ├─ models.ts            # zod schemas + types (Goal/Project/Task/Event, Priority/Status)
│  ├─ urgency.ts           # pure polynomial (direct port of urgency.py)
│  ├─ service.ts           # orchestration, graph resolution, ready-list, event logging
│  ├─ store/sqlite.ts      # better-sqlite3 implementation of the Store interface
│  ├─ store/index.ts       # Store interface
│  ├─ config.ts            # settings (coefficients + LLM config) in userData/settings.json
│  └─ llm/                 # gemini client + whatnow/groom/tune/decompose + coercion schemas
├─ src/                    # React renderer
│  ├─ App.tsx, routes, components/, hooks/ (TanStack Query), theme/ (Catppuccin tokens)
├─ tests/                  # vitest — ported from GoalKeeper/tests
└─ electron-builder config # AppImage + deb (Linux), NSIS (Windows)
```

---

## 3. Core port (deterministic layer)

Faithful 1:1 port; behavior must match the Python.

- **models.ts** — zod schemas for `Goal`, `Project`, `Task`, `Event`; `Priority`
  (high/medium/low/none), `Status` (pending/active/done), `EventKind`. `Task.seq` (small int ref),
  `depends: string[]`, `tags: string[]`, `urgency: number` (cached). Ids: 8-char hex (port `gen_id`).
  Timestamps ISO-8601 UTC.
- **urgency.ts** — pure `urgency(task, {now, blockingCount, isBlocked, goalPriority, coeffs})`.
  Ports every term exactly: due-proximity ramp over `dueHorizonDays` + flat `overdue`, priority,
  age ramp over `ageHorizonDays`, `active`, `blocking`/`blocked`, `tag_next` (the `next` tag),
  fractional goal-priority inheritance (`_PRIORITY_SCALE` = high 1.0 / med 0.65 / low 0.3 / none 0).
  Result rounded to 4 decimals. **Dates compared in whole days** — port Python `date` day-diff
  semantics precisely (UTC calendar days; no timezone drift).
- **service.ts** — `score()` (resolve blocking counts + goal inheritance, recompute urgency for all
  not-done tasks), `readyTasks()` (not-done, not-blocked, sorted by `-urgency` then `seq`),
  add/start/complete/modify/delete for goals/projects/tasks. **Event logging parity is critical:**
  `_log` records the task's rank in the ready-list *at that moment*; `complete_task` logs BEFORE the
  status transition (so rank reflects the pre-completion state). This event stream feeds `tune`.
- **store/sqlite.ts** — `better-sqlite3` (synchronous, prebuilt binaries for Linux + Windows).
  Tables: `goals`, `projects`, `tasks`, `events`. Implements the full Store interface including
  `next_seq()` (monotonic task seq). Schema created idempotently on open. Single-file DB.
- **config.ts** — coefficients (`UrgencyConfig`, 13 fields with the current defaults: due 12,
  dueHorizonDays 14, overdue 6, priorityHigh 6, priorityMedium 3.9, priorityLow 1.8, age 2,
  ageHorizonDays 30, active 4, blocking 5, blocked −5, tagNext 8, goalPriority 3) plus LLM config.
  Persisted to `userData/settings.json`. `tune` rewrites only the coefficients block.

---

## 4. LLM judgment layer (advisory)

All four features are **advisory** — they propose; nothing mutates state until the user accepts.
Ported to `@google/genai` with the same string-coerced structured-output schemas (Gemini is
unreliable with numeric/optional-union fields; keep the proven coercion pattern in zod).

| Feature | Input | Output schema | UI |
|---|---|---|---|
| **Now** (`whatnow`) | minutes available, energy (low/med/high) | `{summary, shortlist:[{ref, reason}]}` | Dashboard panel + Now view: ranked picks, Start/Re-ask/Dismiss |
| **Groom** | full backlog | `{ops:[{op, task_ref, detail, value, subtasks, merge_into}]}` ; op ∈ split / set_deadline / set_priority / add_tag / merge_duplicate / mark_stale | Review sheet: per-op Accept/Reject |
| **Tune** | events (completion order vs predicted rank) | `{summary, deltas:[{name, new_value, reason}]}` | Review sheet: per-coefficient Accept/Reject; shows old→new |
| **Decompose** | a goal | `{projects:[{title, description, tasks:[{title, priority, due_offset_days, estimate_minutes, tags, depends_on}]}]}` | Review sheet: editable proposed tree before save |

- **Models:** default `gemini-2.5-pro` for judgment, `gemini-2.5-flash` for lighter calls (mirror
  the CLI's `model` / `fast_model`).
- **Auth (design decision — flag for review):** desktop uses the **Gemini Developer API with a
  user-supplied API key**, entered in **Settings** and stored via Electron **`safeStorage`** (OS
  keychain). This avoids requiring `gcloud`/ADC on Windows. The entire LLM layer is **optional**:
  with no key, the app is fully functional (deterministic engine only), and LLM actions show a
  "add a Gemini API key in Settings" affordance. (Alternative kept open: Vertex AI + ADC for users
  who already have it — could be a second auth mode later. Not in scope for v1.)
- Response caching (the CLI's `cache.py`, TTL 24h) ported to a small keyed cache in the DB to avoid
  repeat spend on identical prompts.

---

## 5. UI design

**Blend of the three explored directions**, approved via hi-fi mockup:
- **Home = Dashboard (direction C):** opens on a command center — the LLM "What now" panel, the
  urgency-ranked Ready list, and goal-progress bars.
- **Backbone = Sidebar + Smart Lists (direction A):** persistent left sidebar (Dashboard / Ready /
  Now / Groom nav on top, then the Goals → Projects tree); selecting any node shows its
  urgency-scored task list in the main pane. Keyboard-driven throughout.
- **Lens = Board toggle (direction B):** every task list has a **List ⇄ Board** switch; Board =
  Pending / Active / Done columns with drag-to-change-status.

### Stack & craft
- **React + TypeScript**, **Tailwind CSS**, **shadcn/ui** components (owned in-repo, fully
  restyleable) over **Radix** primitives (accessible dialogs/dropdowns/context menus).
- **Theme:** **Catppuccin** — Mocha (dark, default) + Latte (light), one toggle; all colors,
  spacing, and radii as design tokens. **Lucide** icons; **Inter** UI font; **JetBrains Mono** for
  ids/urgency scores. Urgency rendered as a **color-graded badge** (blue → peach → red as it climbs).
- **Desktop-native feel:**
  - **Command palette (`⌘/Ctrl-K`, cmdk)** mapping every CLI verb to an instant action — the
    primary power-user path.
  - **Frameless custom title bar** with per-OS window controls.
  - **Right-click context menus** on tasks (start / done / modify / set priority / delete).
  - **Drag-and-drop kanban** via **dnd-kit**.
  - **Toasts (sonner)** for feedback, especially Accept/Reject on LLM suggestions.
  - **Virtualized lists (TanStack Virtual)** for large backlogs.
  - **Subtle motion (Framer Motion)** on panel/sheet transitions and list reorders.
  - Considered **empty states, loading skeletons, keyboard shortcuts** throughout.

### Feature coverage (every CLI capability has a GUI path)
Goals: add / list / show / done / delete / **decompose**. Projects: add (under goal) / list / show /
done / delete. Tasks: add (priority, due, estimate, tags, dependencies) / list with live urgency /
ready / start / done / modify / delete. Dashboard. LLM: Now / Groom / Tune. Settings: urgency
coefficients (editable), theme, Gemini API key, DB location, backend info.

---

## 6. Data flow

- Renderer calls `window.gk.*` (e.g. `listTasks`, `score`, `ready`, `startTask`, `runNow`).
- **TanStack Query** caches these; mutations (start/done/modify) do **optimistic updates** with
  background re-score + invalidation, so the UI feels instant.
- Main validates every inbound payload with zod, calls the core, returns plain JSON.

---

## 7. Data migration

The user already has live GoalKeeper data (goals/projects/tasks/events). v1 ships a **one-time
import**: on first run, if a legacy SQLite DB is found (or via Settings → Import), read the existing
`goalkeeper.db` and copy all four tables into the new store. Schemas are the same shape, so this is
a direct row copy with validation. (Optional Mongo export importer is out of scope for v1 but the
importer is written to accept a JSON dump, so a Mongo export can be fed in manually.)

---

## 8. Packaging & distribution

- **electron-builder** targets: **Linux** AppImage + `.deb` (Ubuntu 26); **Windows** NSIS `.exe`.
- `better-sqlite3` native module: use prebuilt binaries per target; verify Windows build from the
  Linux dev host, else build Windows artifacts in CI (GitHub Actions matrix: ubuntu-latest +
  windows-latest). Code-signing deferred (personal use); document the unsigned-binary caveat.
- Auto-update: out of scope for v1.

---

## 9. Testing strategy

- **Port the pytest suite to vitest first** — the urgency polynomial and service/ready-list/event
  tests are the **parity oracle**. The TS engine must make the ported tests pass before UI work.
- Unit: `urgency.ts`, `service.ts`, `store/sqlite.ts` (against a temp DB), LLM coercion schemas
  (with mocked responses).
- Integration: IPC round-trips (main ↔ preload contract).
- A small **golden-parity check**: run identical scenarios through the Python and TS engines and
  diff urgency scores + ready-list ordering, to catch any date/rounding drift.
- Renderer: component tests for the review panels' Accept/Reject logic.

---

## 10. Build sequence (for the implementation plan)

1. Scaffold electron-vite + React + Tailwind + shadcn; window + custom title bar; Catppuccin tokens.
2. Port `models.ts` + `urgency.ts`; port those tests → green (parity oracle).
3. Port `store/sqlite.ts` (better-sqlite3) + `service.ts`; port service/event tests → green.
4. Typed IPC (main/preload/`window.gk`) + TanStack Query hooks.
5. UI: sidebar + Dashboard + task List view (+ add/edit forms) + optimistic mutations.
6. Board view (dnd-kit) + List⇄Board toggle; command palette; context menus.
7. LLM layer (`@google/genai`) + Settings (API key via safeStorage) + Now/Groom/Tune/Decompose
   review panels.
8. Data migration importer.
9. Packaging (AppImage/deb + NSIS), parity check, polish (empty states, skeletons, motion).

---

## 11. Open decisions (please confirm on review)

1. **LLM auth:** Gemini Developer API key in Settings (recommended, described above) vs. keeping
   Vertex AI + ADC. Recommendation: API key for v1.
2. **New repo vs. in-place:** build the desktop app as a **new sibling** (`goalkeeper-desktop`) that
   ports the core, leaving the Python CLI intact — vs. adding it inside the existing repo.
   Recommendation: new sibling repo, core ported cleanly; the Python project stays as-is.
3. **Framework:** React confirmed. (Svelte remains a lighter alternative if ever desired.)

# GoalKeeper Desktop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the GoalKeeper Python CLI core to TypeScript and ship it as a self-contained Electron desktop app (Ubuntu 26 + Windows 11) with a Catppuccin React UI, preserving the deterministic urgency engine's behavior exactly.

**Architecture:** Electron three-process split (main owns the ported engine + better-sqlite3 DB; preload exposes a typed `window.gk` over `contextBridge`; React renderer calls it via TanStack Query). The deterministic core (`core/`) has no Electron imports and is unit-tested in isolation against tests ported from the Python suite (the parity oracle). The advisory Gemini layer is optional, keyed by a user API key stored in the OS keychain.

**Tech Stack:** TypeScript, Electron, electron-vite, React, Tailwind + shadcn/ui + Radix, Catppuccin, better-sqlite3, zod, TanStack Query/Virtual, dnd-kit, cmdk, sonner, Framer Motion, `@google/genai`, vitest, electron-builder. Package manager: **pnpm**.

**Reference source (read-only, for parity):** `../GoalKeeper/src/goalkeeper/` and `../GoalKeeper/tests/`.

**Repo:** new sibling `/home/mohammed/dev/PortfolioProjects/goalkeeper-desktop`.

---

## File Structure

```
goalkeeper-desktop/
├─ package.json, tsconfig.json, electron.vite.config.ts, vitest.config.ts
├─ electron-builder.yml
├─ electron/
│  ├─ main.ts            # app lifecycle, BrowserWindow, registers IPC
│  ├─ preload.ts         # contextBridge → window.gk (typed)
│  └─ ipc.ts             # ipcMain.handle channels → core Service + LLM
├─ core/
│  ├─ models.ts          # zod schemas + types + gen_id/nowIso
│  ├─ urgency.ts         # pure polynomial (parity-critical)
│  ├─ config.ts          # UrgencyConfig + AppConfig, load/save to userData
│  ├─ store/index.ts     # Store interface
│  ├─ store/sqlite.ts    # better-sqlite3 implementation
│  ├─ service.ts         # orchestration, ready-list, event logging
│  ├─ migrate.ts         # one-time import from legacy goalkeeper.db
│  └─ llm/
│     ├─ schemas.ts      # string-coerced draft schemas + coercers
│     ├─ client.ts       # @google/genai wrapper (key from keychain)
│     ├─ whatnow.ts, groom.ts, tune.ts, decompose.ts
├─ src/                  # React renderer
│  ├─ main.tsx, App.tsx, gk.d.ts (window.gk types)
│  ├─ lib/queryClient.ts, lib/gk.ts (thin wrappers), theme/catppuccin.css
│  ├─ components/  (Sidebar, TitleBar, TaskList, TaskRow, Board, TaskForm,
│  │               CommandPalette, panels/{NowPanel,GroomSheet,TuneSheet,DecomposeSheet},
│  │               Settings, ui/… shadcn)
│  ├─ routes/ (Dashboard, ReadyView, GoalView, ProjectView, NowView)
│  └─ hooks/ (useTasks, useReady, useGoals, useMutations)
└─ tests/               # vitest — ported from GoalKeeper/tests
```

**Path conventions used throughout:** repo root is `goalkeeper-desktop/`. All `git` commands run from there.

---

## Phase 0 — Scaffold

### Task 0.1: Initialize repo and toolchain

**Files:**
- Create: `goalkeeper-desktop/package.json`, `tsconfig.json`, `electron.vite.config.ts`, `vitest.config.ts`, `.gitignore`

- [ ] **Step 1: Create project and git repo**

Run:
```bash
mkdir -p /home/mohammed/dev/PortfolioProjects/goalkeeper-desktop
cd /home/mohammed/dev/PortfolioProjects/goalkeeper-desktop
git init -q
pnpm init
```

- [ ] **Step 2: Install dependencies**

Run:
```bash
pnpm add -D electron electron-vite electron-builder typescript vite @vitejs/plugin-react vitest @types/node @types/better-sqlite3
pnpm add react react-dom better-sqlite3 zod @google/genai
pnpm add @tanstack/react-query @tanstack/react-virtual
pnpm add tailwindcss @tailwindcss/vite class-variance-authority clsx tailwind-merge lucide-react
pnpm add @dnd-kit/core @dnd-kit/sortable cmdk sonner framer-motion react-hook-form @hookform/resolvers
```
Expected: installs succeed; `better-sqlite3` compiles or fetches a prebuilt binary.

- [ ] **Step 3: Write `.gitignore`**

```
node_modules/
out/
dist/
*.log
.DS_Store
```

- [ ] **Step 4: Write `tsconfig.json`**

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "strict": true,
    "jsx": "react-jsx",
    "esModuleInterop": true,
    "skipLibCheck": true,
    "types": ["node"],
    "baseUrl": ".",
    "paths": { "@core/*": ["core/*"], "@/*": ["src/*"] }
  },
  "include": ["electron", "core", "src", "tests"]
}
```

- [ ] **Step 5: Write `vitest.config.ts`**

```ts
import { defineConfig } from 'vitest/config'
export default defineConfig({
  test: { environment: 'node', include: ['tests/**/*.test.ts'], globals: true },
  resolve: { alias: { '@core': new URL('./core', import.meta.url).pathname } },
})
```

- [ ] **Step 6: Write `electron.vite.config.ts`**

```ts
import { defineConfig } from 'electron-vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  main: { build: { rollupOptions: { input: 'electron/main.ts' } } },
  preload: { build: { rollupOptions: { input: 'electron/preload.ts' } } },
  renderer: {
    root: 'src',
    plugins: [react(), tailwind()],
    build: { rollupOptions: { input: 'src/index.html' } },
  },
})
```

- [ ] **Step 7: Add scripts to `package.json`**

Set `"main": "out/main/main.js"` and:
```json
"scripts": {
  "dev": "electron-vite dev",
  "build": "electron-vite build",
  "test": "vitest run",
  "test:watch": "vitest",
  "dist": "electron-vite build && electron-builder"
}
```

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "chore: scaffold electron-vite + react + vitest toolchain"
```

### Task 0.2: Verify vitest runs

- [ ] **Step 1: Write a smoke test** — Create `tests/smoke.test.ts`

```ts
import { describe, it, expect } from 'vitest'
describe('smoke', () => { it('runs', () => { expect(1 + 1).toBe(2) }) })
```

- [ ] **Step 2: Run it**

Run: `pnpm test`
Expected: 1 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/smoke.test.ts && git commit -m "test: vitest smoke test"
```

---

## Phase 1 — Domain models (`core/models.ts`)

Port `models.py`. Zod schemas + inferred types.

### Task 1.1: Enums and id/time helpers

**Files:** Create `core/models.ts`, `tests/models.test.ts`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, it, expect } from 'vitest'
import { genId, Priority, Status, taskSchema } from '@core/models'

describe('models', () => {
  it('genId is 8 hex chars', () => { expect(genId()).toMatch(/^[0-9a-f]{8}$/) })
  it('priority enum values', () => { expect(Priority.HIGH).toBe('high') })
  it('task defaults', () => {
    const t = taskSchema.parse({ title: 'x' })
    expect(t.status).toBe(Status.PENDING)
    expect(t.priority).toBe(Priority.NONE)
    expect(t.tags).toEqual([]); expect(t.depends).toEqual([])
    expect(t.urgency).toBe(0); expect(t.seq).toBe(0)
    expect(t.id).toMatch(/^[0-9a-f]{8}$/)
  })
})
```

- [ ] **Step 2: Run to verify it fails**

Run: `pnpm test tests/models.test.ts`
Expected: FAIL (cannot find module `@core/models`).

- [ ] **Step 3: Implement `core/models.ts`**

```ts
import { z } from 'zod'
import { randomUUID } from 'node:crypto'

export const genId = () => randomUUID().replace(/-/g, '').slice(0, 8)
export const nowIso = () => new Date().toISOString()

export const Priority = { HIGH: 'high', MEDIUM: 'medium', LOW: 'low', NONE: 'none' } as const
export const Status = { PENDING: 'pending', ACTIVE: 'active', DONE: 'done' } as const
export const EventKind = { CREATED: 'created', STARTED: 'started', COMPLETED: 'completed', MODIFIED: 'modified' } as const

const priority = z.enum(['high', 'medium', 'low', 'none'])
const status = z.enum(['pending', 'active', 'done'])

export const goalSchema = z.object({
  id: z.string().default(genId), title: z.string(), description: z.string().default(''),
  horizon: z.string().nullable().default(null), priority: priority.default('none'),
  status: status.default('pending'), created_at: z.string().default(nowIso),
})
export const projectSchema = z.object({
  id: z.string().default(genId), goal_id: z.string().nullable().default(null),
  title: z.string(), description: z.string().default(''), status: status.default('pending'),
  created_at: z.string().default(nowIso),
})
export const taskSchema = z.object({
  id: z.string().default(genId), seq: z.number().int().default(0),
  project_id: z.string().nullable().default(null), title: z.string(),
  description: z.string().default(''), status: status.default('pending'),
  priority: priority.default('none'), due: z.string().nullable().default(null),
  estimate_minutes: z.number().int().nullable().default(null),
  tags: z.array(z.string()).default([]), depends: z.array(z.string()).default([]),
  created_at: z.string().default(nowIso), started_at: z.string().nullable().default(null),
  completed_at: z.string().nullable().default(null), urgency: z.number().default(0),
})
export const eventSchema = z.object({
  id: z.string().default(genId), ts: z.string().default(nowIso), task_id: z.string(),
  kind: z.enum(['created', 'started', 'completed', 'modified']),
  urgency_at: z.number().nullable().default(null),
  urgency_rank_at: z.number().int().nullable().default(null),
  ready_count_at: z.number().int().nullable().default(null),
})
export type Goal = z.infer<typeof goalSchema>
export type Project = z.infer<typeof projectSchema>
export type Task = z.infer<typeof taskSchema>
export type Event = z.infer<typeof eventSchema>
```

> Note: `due`/`horizon` stored as `YYYY-MM-DD` strings (matching Python `date` ISO); helpers in urgency.ts parse them as calendar dates.

- [ ] **Step 4: Run to verify it passes**

Run: `pnpm test tests/models.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add core/models.ts tests/models.test.ts
git commit -m "feat(core): port domain models as zod schemas"
```

---

## Phase 2 — Urgency engine (`core/urgency.ts`) — PARITY ORACLE

Port `urgency.py` + `UrgencyConfig` defaults. Port the full `tests/test_urgency.py`. Dates compared in **whole calendar days, UTC** to match Python `date` arithmetic.

### Task 2.1: UrgencyConfig defaults

**Files:** Create `core/config.ts` (coefficients only for now), `tests/config.test.ts`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, it, expect } from 'vitest'
import { defaultUrgencyConfig } from '@core/config'
describe('UrgencyConfig', () => {
  it('matches Python defaults', () => {
    const c = defaultUrgencyConfig()
    expect(c).toMatchObject({
      due: 12, due_horizon_days: 14, overdue: 6, priority_high: 6, priority_medium: 3.9,
      priority_low: 1.8, age: 2, age_horizon_days: 30, active: 4, blocking: 5,
      blocked: -5, tag_next: 8, goal_priority: 3,
    })
  })
})
```

- [ ] **Step 2: Run to verify it fails** — Run: `pnpm test tests/config.test.ts` → FAIL.

- [ ] **Step 3: Implement (partial `core/config.ts`)**

```ts
export interface UrgencyConfig {
  due: number; due_horizon_days: number; overdue: number
  priority_high: number; priority_medium: number; priority_low: number
  age: number; age_horizon_days: number; active: number
  blocking: number; blocked: number; tag_next: number; goal_priority: number
}
export const defaultUrgencyConfig = (): UrgencyConfig => ({
  due: 12, due_horizon_days: 14, overdue: 6, priority_high: 6, priority_medium: 3.9,
  priority_low: 1.8, age: 2, age_horizon_days: 30, active: 4, blocking: 5,
  blocked: -5, tag_next: 8, goal_priority: 3,
})
```

- [ ] **Step 4: Run to verify it passes** — Run: `pnpm test tests/config.test.ts` → PASS.

- [ ] **Step 5: Commit**

```bash
git add core/config.ts tests/config.test.ts
git commit -m "feat(core): port UrgencyConfig defaults"
```

### Task 2.2: Port urgency() with the full ported test suite

**Files:** Create `core/urgency.ts`, `tests/urgency.test.ts`

- [ ] **Step 1: Write the failing tests** (ported 1:1 from `tests/test_urgency.py` — reference that file and translate every case)

```ts
import { describe, it, expect } from 'vitest'
import { defaultUrgencyConfig } from '@core/config'
import { urgency } from '@core/urgency'
import { taskSchema, Priority, Status, type Task } from '@core/models'

const NOW = '2026-05-27'
const C = defaultUrgencyConfig()
const task = (over: Partial<Task> = {}): Task =>
  taskSchema.parse({ title: 't', created_at: '2026-05-27T00:00:00+00:00', ...over })

describe('urgency', () => {
  it('empty task is zero', () => { expect(urgency(task(), { now: NOW, coeffs: C })).toBe(0) })

  it('priority terms', () => {
    expect(urgency(task({ priority: Priority.HIGH }), { now: NOW, coeffs: C })).toBe(C.priority_high)
    expect(urgency(task({ priority: Priority.MEDIUM }), { now: NOW, coeffs: C })).toBe(C.priority_medium)
    expect(urgency(task({ priority: Priority.LOW }), { now: NOW, coeffs: C })).toBe(C.priority_low)
  })

  it('overdue gets due + overdue', () => {
    expect(urgency(task({ due: '2026-05-20' }), { now: NOW, coeffs: C })).toBe(C.due + C.overdue)
  })
  it('due today is the overdue boundary', () => {
    expect(urgency(task({ due: NOW }), { now: NOW, coeffs: C })).toBe(C.due + C.overdue)
  })
  it('due proximity ramps', () => {
    const near = urgency(task({ due: '2026-05-28' }), { now: NOW, coeffs: C })
    const far = urgency(task({ due: '2026-06-05' }), { now: NOW, coeffs: C })
    expect(far).toBeGreaterThan(0); expect(near).toBeGreaterThan(far); expect(near).toBeLessThan(C.due)
  })
  it('due beyond horizon adds nothing', () => {
    expect(urgency(task({ due: '2026-07-01' }), { now: NOW, coeffs: C })).toBe(0)
  })
  it('age ramps and caps', () => {
    expect(urgency(task({ created_at: '2026-04-01T00:00:00+00:00' }), { now: NOW, coeffs: C })).toBe(C.age)
  })
  it('active boost', () => {
    expect(urgency(task({ status: Status.ACTIVE }), { now: NOW, coeffs: C })).toBe(C.active)
  })
  it('blocking and blocked terms', () => {
    expect(urgency(task(), { now: NOW, coeffs: C, blockingCount: 2 })).toBe(C.blocking)
    expect(urgency(task(), { now: NOW, coeffs: C, isBlocked: true })).toBe(C.blocked)
  })
  it('next tag', () => {
    expect(urgency(task({ tags: ['next'] }), { now: NOW, coeffs: C })).toBe(C.tag_next)
  })
  it('goal priority inheritance is fractional', () => {
    expect(urgency(task(), { now: NOW, coeffs: C, goalPriority: Priority.HIGH })).toBe(C.goal_priority * 1.0)
    expect(urgency(task(), { now: NOW, coeffs: C, goalPriority: Priority.MEDIUM })).toBeCloseTo(C.goal_priority * 0.65, 4)
  })
})
```
> Open `../GoalKeeper/tests/test_urgency.py` and ensure **every** `test_*` there has a counterpart here (add any missing: combined-terms, rounding, etc.).

- [ ] **Step 2: Run to verify they fail** — Run: `pnpm test tests/urgency.test.ts` → FAIL (no `urgency`).

- [ ] **Step 3: Implement `core/urgency.ts`**

```ts
import type { UrgencyConfig } from './config'
import { Priority, Status, type Task } from './models'

const PRIORITY_SCALE: Record<string, number> = { high: 1.0, medium: 0.65, low: 0.3, none: 0.0 }

const priorityTerm = (p: string, c: UrgencyConfig) =>
  ({ high: c.priority_high, medium: c.priority_medium, low: c.priority_low, none: 0 }[p] ?? 0)

/** Whole-day difference (b - a) in UTC calendar days, matching Python date subtraction. */
const dayDiff = (a: string, b: string): number => {
  const da = new Date(a + 'T00:00:00Z').getTime()
  const db = new Date(b + 'T00:00:00Z').getTime()
  return Math.round((db - da) / 86_400_000)
}
const createdDate = (t: Task): string | null => {
  const d = new Date(t.created_at)
  return isNaN(d.getTime()) ? null : d.toISOString().slice(0, 10)
}

export interface UrgencyCtx {
  now: string; coeffs: UrgencyConfig
  blockingCount?: number; isBlocked?: boolean; goalPriority?: string
}

export function urgency(task: Task, ctx: UrgencyCtx): number {
  const { now, coeffs: c, blockingCount = 0, isBlocked = false, goalPriority = Priority.NONE } = ctx
  let score = 0
  if (task.due != null) {
    const daysUntil = dayDiff(now, task.due)
    if (daysUntil <= 0) score += c.due + c.overdue
    else if (daysUntil < c.due_horizon_days)
      score += c.due * ((c.due_horizon_days - daysUntil) / c.due_horizon_days)
  }
  score += priorityTerm(task.priority, c)
  const created = createdDate(task)
  if (created != null && c.age_horizon_days > 0) {
    const ageDays = Math.max(0, dayDiff(created, now))
    score += c.age * Math.min(1.0, ageDays / c.age_horizon_days)
  }
  if (task.status === Status.ACTIVE) score += c.active
  if (blockingCount > 0) score += c.blocking
  if (isBlocked) score += c.blocked
  if (task.tags.includes('next')) score += c.tag_next
  score += c.goal_priority * (PRIORITY_SCALE[goalPriority] ?? 0)
  return Math.round(score * 10000) / 10000
}
```

- [ ] **Step 4: Run to verify they pass** — Run: `pnpm test tests/urgency.test.ts` → PASS (all).

- [ ] **Step 5: Commit**

```bash
git add core/urgency.ts tests/urgency.test.ts
git commit -m "feat(core): port deterministic urgency engine with full parity tests"
```

---

## Phase 3 — Storage (`core/store/`)

Port the `Store` protocol and a `better-sqlite3` implementation. Port `tests/test_store.py`.

### Task 3.1: Store interface

**Files:** Create `core/store/index.ts`

- [ ] **Step 1: Write the interface** (no test — pure type)

```ts
import type { Goal, Project, Task, Event } from '../models'
export interface Store {
  addGoal(g: Goal): Goal; getGoal(id: string): Goal | null; listGoals(): Goal[]
  updateGoal(g: Goal): void; deleteGoal(id: string): void
  addProject(p: Project): Project; getProject(id: string): Project | null
  listProjects(goalId?: string | null): Project[]; updateProject(p: Project): void; deleteProject(id: string): void
  addTask(t: Task): Task; getTask(idOrSeq: string | number): Task | null
  listTasks(projectId?: string | null, status?: string | null): Task[]
  updateTask(t: Task): void; deleteTask(id: string): void; nextSeq(): number
  logEvent(e: Event): void; allEvents(): Event[]; eventsFor(taskId: string): Event[]
}
```

- [ ] **Step 2: Commit**

```bash
git add core/store/index.ts && git commit -m "feat(core): Store interface"
```

### Task 3.2: SQLite store (TDD)

**Files:** Create `core/store/sqlite.ts`, `tests/store.test.ts`

- [ ] **Step 1: Write the failing test** (mirror `tests/test_store.py`: round-trips, seq increment, list filters, delete, events)

```ts
import { describe, it, expect, beforeEach } from 'vitest'
import { SqliteStore } from '@core/store/sqlite'
import { goalSchema, projectSchema, taskSchema, eventSchema } from '@core/models'

let s: SqliteStore
beforeEach(() => { s = new SqliteStore(':memory:') })

describe('SqliteStore', () => {
  it('round-trips a goal', () => {
    const g = s.addGoal(goalSchema.parse({ title: 'G' }))
    expect(s.getGoal(g.id)?.title).toBe('G')
    expect(s.listGoals()).toHaveLength(1)
  })
  it('nextSeq increments', () => {
    expect(s.nextSeq()).toBe(1); expect(s.nextSeq()).toBe(2)
  })
  it('task seq + lookup by seq and id', () => {
    const t = s.addTask(taskSchema.parse({ title: 'T', seq: s.nextSeq() }))
    expect(s.getTask(t.seq)?.id).toBe(t.id)
    expect(s.getTask(t.id)?.seq).toBe(t.seq)
  })
  it('list tasks filters by project and status', () => {
    const p = s.addProject(projectSchema.parse({ title: 'P' }))
    s.addTask(taskSchema.parse({ title: 'a', project_id: p.id, seq: s.nextSeq() }))
    s.addTask(taskSchema.parse({ title: 'b', seq: s.nextSeq() }))
    expect(s.listTasks(p.id)).toHaveLength(1)
    expect(s.listTasks(null, 'pending')).toHaveLength(2)
  })
  it('delete removes rows', () => {
    const t = s.addTask(taskSchema.parse({ title: 'x', seq: s.nextSeq() }))
    s.deleteTask(t.id); expect(s.getTask(t.id)).toBeNull()
  })
  it('events append and query', () => {
    s.logEvent(eventSchema.parse({ task_id: 'abc', kind: 'created' }))
    expect(s.allEvents()).toHaveLength(1)
    expect(s.eventsFor('abc')).toHaveLength(1)
  })
})
```

- [ ] **Step 2: Run to verify it fails** — Run: `pnpm test tests/store.test.ts` → FAIL.

- [ ] **Step 3: Implement `core/store/sqlite.ts`**

```ts
import Database from 'better-sqlite3'
import type { Store } from './index'
import { goalSchema, projectSchema, taskSchema, eventSchema, type Goal, type Project, type Task, type Event } from '../models'

const J = JSON.stringify
export class SqliteStore implements Store {
  private db: Database.Database
  constructor(path: string) {
    this.db = new Database(path)
    this.db.pragma('journal_mode = WAL')
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS goals(id TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, goal_id TEXT, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, seq INTEGER, project_id TEXT, status TEXT, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, task_id TEXT, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER);
      INSERT OR IGNORE INTO meta(k, v) VALUES('seq', 0);
    `)
  }
  // goals
  addGoal(g: Goal) { this.db.prepare('INSERT INTO goals(id,data) VALUES(?,?)').run(g.id, J(g)); return g }
  getGoal(id: string) { const r = this.db.prepare('SELECT data FROM goals WHERE id=?').get(id) as any; return r ? goalSchema.parse(JSON.parse(r.data)) : null }
  listGoals() { return (this.db.prepare('SELECT data FROM goals').all() as any[]).map(r => goalSchema.parse(JSON.parse(r.data))) }
  updateGoal(g: Goal) { this.db.prepare('UPDATE goals SET data=? WHERE id=?').run(J(g), g.id) }
  deleteGoal(id: string) { this.db.prepare('DELETE FROM goals WHERE id=?').run(id) }
  // projects
  addProject(p: Project) { this.db.prepare('INSERT INTO projects(id,goal_id,data) VALUES(?,?,?)').run(p.id, p.goal_id, J(p)); return p }
  getProject(id: string) { const r = this.db.prepare('SELECT data FROM projects WHERE id=?').get(id) as any; return r ? projectSchema.parse(JSON.parse(r.data)) : null }
  listProjects(goalId?: string | null) {
    const rows = goalId ? this.db.prepare('SELECT data FROM projects WHERE goal_id=?').all(goalId)
                        : this.db.prepare('SELECT data FROM projects').all()
    return (rows as any[]).map(r => projectSchema.parse(JSON.parse(r.data)))
  }
  updateProject(p: Project) { this.db.prepare('UPDATE projects SET goal_id=?,data=? WHERE id=?').run(p.goal_id, J(p), p.id) }
  deleteProject(id: string) { this.db.prepare('DELETE FROM projects WHERE id=?').run(id) }
  // tasks
  addTask(t: Task) { this.db.prepare('INSERT INTO tasks(id,seq,project_id,status,data) VALUES(?,?,?,?,?)').run(t.id, t.seq, t.project_id, t.status, J(t)); return t }
  getTask(idOrSeq: string | number) {
    const r = (typeof idOrSeq === 'number' || /^\d+$/.test(String(idOrSeq)))
      ? this.db.prepare('SELECT data FROM tasks WHERE seq=?').get(Number(idOrSeq))
      : this.db.prepare('SELECT data FROM tasks WHERE id=?').get(idOrSeq)
    return r ? taskSchema.parse(JSON.parse((r as any).data)) : null
  }
  listTasks(projectId?: string | null, status?: string | null) {
    const where: string[] = [], args: any[] = []
    if (projectId) { where.push('project_id=?'); args.push(projectId) }
    if (status) { where.push('status=?'); args.push(status) }
    const sql = 'SELECT data FROM tasks' + (where.length ? ' WHERE ' + where.join(' AND ') : '')
    return (this.db.prepare(sql).all(...args) as any[]).map(r => taskSchema.parse(JSON.parse(r.data)))
  }
  updateTask(t: Task) { this.db.prepare('UPDATE tasks SET seq=?,project_id=?,status=?,data=? WHERE id=?').run(t.seq, t.project_id, t.status, J(t), t.id) }
  deleteTask(id: string) { this.db.prepare('DELETE FROM tasks WHERE id=?').run(id) }
  nextSeq() { this.db.prepare('UPDATE meta SET v=v+1 WHERE k=\'seq\'').run(); return (this.db.prepare('SELECT v FROM meta WHERE k=\'seq\'').get() as any).v }
  // events
  logEvent(e: Event) { this.db.prepare('INSERT INTO events(id,task_id,data) VALUES(?,?,?)').run(e.id, e.task_id, J(e)) }
  allEvents() { return (this.db.prepare('SELECT data FROM events').all() as any[]).map(r => eventSchema.parse(JSON.parse(r.data))) }
  eventsFor(taskId: string) { return (this.db.prepare('SELECT data FROM events WHERE task_id=?').all(taskId) as any[]).map(r => eventSchema.parse(JSON.parse(r.data))) }
}
```

- [ ] **Step 4: Run to verify it passes** — Run: `pnpm test tests/store.test.ts` → PASS.

- [ ] **Step 5: Commit**

```bash
git add core/store/sqlite.ts tests/store.test.ts
git commit -m "feat(core): better-sqlite3 Store implementation"
```

---

## Phase 4 — Service (`core/service.ts`)

Port `service.py`: scoring with graph resolution + goal inheritance, ready-list ordering, and **event-logging parity** (rank captured at the moment; complete logs before transition). Port `tests/test_service.py`.

### Task 4.1: Service scoring + ready-list (TDD)

**Files:** Create `core/service.ts`, `tests/service.test.ts`

- [ ] **Step 1: Write the failing test** (mirror `tests/test_service.py`; include the ordering + inheritance + blocking cases)

```ts
import { describe, it, expect, beforeEach } from 'vitest'
import { SqliteStore } from '@core/store/sqlite'
import { Service } from '@core/service'
import { defaultUrgencyConfig } from '@core/config'
import { Priority } from '@core/models'

let svc: Service
beforeEach(() => { svc = new Service(new SqliteStore(':memory:'), defaultUrgencyConfig()) })
const NOW = '2026-05-27'

describe('Service', () => {
  it('add/start/complete lifecycle', () => {
    const t = svc.addTask('write tests', {})
    expect(svc.startTask(t.seq)?.status).toBe('active')
    expect(svc.completeTask(t.seq)?.status).toBe('done')
  })
  it('ready excludes blocked tasks', () => {
    const a = svc.addTask('a', {})
    const b = svc.addTask('b', { depends: [a.id] })
    const ready = svc.readyTasks(NOW).map(t => t.id)
    expect(ready).toContain(a.id); expect(ready).not.toContain(b.id)
  })
  it('ready sorted by urgency desc then seq', () => {
    svc.addTask('low', {})
    svc.addTask('high', { priority: Priority.HIGH })
    const ready = svc.readyTasks(NOW)
    expect(ready[0].title).toBe('high')
  })
  it('goal priority inherits into task urgency', () => {
    const g = svc.addGoal('G', { priority: Priority.HIGH })
    const p = svc.addProject('P', { goalId: g.id })
    const t = svc.addTask('t', { projectId: p.id })
    const scored = svc.score(NOW).find(x => x.id === t.id)!
    expect(scored.urgency).toBeGreaterThan(0)
  })
  it('logs an event with rank on create', () => {
    const t = svc.addTask('t', {})
    const evts = svc.store.eventsFor(t.id)
    expect(evts[0].kind).toBe('created')
    expect(evts[0].urgency_rank_at).toBe(1)
  })
})
```

- [ ] **Step 2: Run to verify it fails** — Run: `pnpm test tests/service.test.ts` → FAIL.

- [ ] **Step 3: Implement `core/service.ts`** (port `service.py` faithfully)

```ts
import type { UrgencyConfig } from './config'
import type { Store } from './store/index'
import { urgency } from './urgency'
import {
  goalSchema, projectSchema, taskSchema, eventSchema, nowIso,
  Priority, Status, type Goal, type Project, type Task,
} from './models'

export class Service {
  constructor(public store: Store, private coeffs: UrgencyConfig) {}

  // goals
  addGoal(title: string, o: { description?: string; priority?: string; horizon?: string | null } = {}): Goal {
    return this.store.addGoal(goalSchema.parse({ title, description: o.description ?? '', priority: o.priority ?? Priority.NONE, horizon: o.horizon ?? null }))
  }
  completeGoal(id: string) { const g = this.store.getGoal(id); if (g) { g.status = Status.DONE; this.store.updateGoal(g) } return g }
  listGoals() { return this.store.listGoals() }
  getGoal(id: string) { return this.store.getGoal(id) }
  deleteGoal(id: string) { this.store.deleteGoal(id) }

  // projects
  addProject(title: string, o: { goalId?: string | null; description?: string } = {}): Project {
    return this.store.addProject(projectSchema.parse({ title, goal_id: o.goalId ?? null, description: o.description ?? '' }))
  }
  completeProject(id: string) { const p = this.store.getProject(id); if (p) { p.status = Status.DONE; this.store.updateProject(p) } return p }
  listProjects(goalId?: string | null) { return this.store.listProjects(goalId) }
  getProject(id: string) { return this.store.getProject(id) }
  deleteProject(id: string) { this.store.deleteProject(id) }

  // tasks
  addTask(title: string, o: { projectId?: string | null; priority?: string; due?: string | null; estimateMinutes?: number | null; tags?: string[]; depends?: string[] } = {}, now?: string): Task {
    const t = this.store.addTask(taskSchema.parse({
      title, seq: this.store.nextSeq(), project_id: o.projectId ?? null, priority: o.priority ?? Priority.NONE,
      due: o.due ?? null, estimate_minutes: o.estimateMinutes ?? null, tags: o.tags ?? [], depends: o.depends ?? [],
    }))
    this.log(t, 'created', now); return t
  }
  startTask(idOrSeq: string | number, now?: string) {
    const t = this.store.getTask(idOrSeq); if (!t) return null
    t.status = Status.ACTIVE; t.started_at = nowIso(); this.store.updateTask(t); this.log(t, 'started', now); return t
  }
  completeTask(idOrSeq: string | number, now?: string) {
    const t = this.store.getTask(idOrSeq); if (!t) return null
    this.log(t, 'completed', now)                 // log BEFORE transition (rank reflects pre-completion)
    t.status = Status.DONE; t.completed_at = nowIso(); this.store.updateTask(t); return t
  }
  modifyTask(t: Task, now?: string) { this.store.updateTask(t); this.log(t, 'modified', now); return t }
  getTask(idOrSeq: string | number) { return this.store.getTask(idOrSeq) }
  deleteTask(id: string) { this.store.deleteTask(id) }
  listTasks(projectId?: string | null, status?: string | null) { return this.store.listTasks(projectId, status) }

  // urgency / ready-list
  private openIndex(): Map<string, Task> {
    return new Map(this.store.listTasks().filter(t => t.status !== Status.DONE).map(t => [t.id, t]))
  }
  private goalPriorityFor(t: Task, pc: Map<string, Project | null>, gc: Map<string, Goal | null>): string {
    if (!t.project_id) return Priority.NONE
    if (!pc.has(t.project_id)) pc.set(t.project_id, this.store.getProject(t.project_id))
    const proj = pc.get(t.project_id); if (!proj || !proj.goal_id) return Priority.NONE
    if (!gc.has(proj.goal_id)) gc.set(proj.goal_id, this.store.getGoal(proj.goal_id))
    return gc.get(proj.goal_id)?.priority ?? Priority.NONE
  }
  score(now?: string): Task[] {
    const n = now ?? new Date().toISOString().slice(0, 10)
    const open = this.openIndex()
    const blocking = new Map<string, number>([...open.keys()].map(k => [k, 0]))
    for (const t of open.values()) for (const dep of t.depends) if (open.has(dep)) blocking.set(dep, (blocking.get(dep) ?? 0) + 1)
    const pc = new Map<string, Project | null>(), gc = new Map<string, Goal | null>()
    const out: Task[] = []
    for (const t of open.values()) {
      const isBlocked = t.depends.some(d => open.has(d))
      t.urgency = urgency(t, { now: n, coeffs: this.coeffs, blockingCount: blocking.get(t.id) ?? 0, isBlocked, goalPriority: this.goalPriorityFor(t, pc, gc) })
      out.push(t)
    }
    return out
  }
  readyTasks(now?: string): Task[] {
    const n = now ?? new Date().toISOString().slice(0, 10)
    const open = this.openIndex()
    return this.score(n).filter(t => !t.depends.some(d => open.has(d)))
      .sort((a, b) => (b.urgency - a.urgency) || (a.seq - b.seq))
  }
  private log(task: Task, kind: 'created' | 'started' | 'completed' | 'modified', now?: string) {
    const ready = this.readyTasks(now)
    const idx = ready.findIndex(t => t.id === task.id)
    const scored = ready.find(t => t.id === task.id)
    this.store.logEvent(eventSchema.parse({
      task_id: task.id, kind, urgency_at: scored?.urgency ?? null,
      urgency_rank_at: idx >= 0 ? idx + 1 : null, ready_count_at: ready.length,
    }))
  }
}
```

- [ ] **Step 4: Run to verify it passes** — Run: `pnpm test tests/service.test.ts` → PASS.

- [ ] **Step 5: Commit**

```bash
git add core/service.ts tests/service.test.ts
git commit -m "feat(core): port Service (scoring, ready-list, event logging)"
```

### Task 4.2: Golden parity check vs Python

**Files:** Create `tests/parity.test.ts`, `scripts/dump_parity.py`

- [ ] **Step 1: Write a Python dumper** `scripts/dump_parity.py` that builds a fixed scenario with the Python `Service` (in-memory SQLite) and prints JSON of `{tasks:[{seq,urgency}], ready:[seq...]}` for `now=2026-05-27`.

```python
import json, sys; sys.path.insert(0, '../GoalKeeper/src')
from datetime import date
from goalkeeper.service import Service
from goalkeeper.store.db import SQLiteStore
from goalkeeper.config import UrgencyConfig
svc = Service(SQLiteStore(':memory:'), UrgencyConfig())
g = svc.add_goal('G', priority='high'); p = svc.add_project('P', goal_id=g.id)
a = svc.add_task('a', project_id=p.id, priority='medium', due=date(2026,5,30))
b = svc.add_task('b', depends=[a.id]); c = svc.add_task('c', tags=['next'])
now = date(2026,5,27)
print(json.dumps({'tasks': [{'seq': t.seq, 'urgency': t.urgency} for t in svc.score(now)],
                  'ready': [t.seq for t in svc.ready_tasks(now)]}, sort_keys=True))
```

- [ ] **Step 2: Generate the golden file**

Run: `cd /home/mohammed/dev/PortfolioProjects/GoalKeeper && .venv/bin/python ../goalkeeper-desktop/scripts/dump_parity.py > ../goalkeeper-desktop/tests/parity.golden.json`

- [ ] **Step 3: Write the TS parity test** replicating the identical scenario through the TS `Service` and asserting `toEqual` against `parity.golden.json` (urgency rounded to 4 dp, same ready order).

- [ ] **Step 4: Run** — Run: `pnpm test tests/parity.test.ts` → PASS. If it fails, the diff localizes the drift (fix `urgency.ts`/`service.ts`, not the test).

- [ ] **Step 5: Commit**

```bash
git add scripts/dump_parity.py tests/parity.test.ts tests/parity.golden.json
git commit -m "test: golden parity check between Python and TS engines"
```

---

## Phase 5 — App config + main/preload/IPC

### Task 5.1: AppConfig (coefficients + LLM settings) in userData

**Files:** Modify `core/config.ts`; Create `tests/appconfig.test.ts`

- [ ] **Step 1: Write the failing test** — a `ConfigStore` that reads/writes JSON at a given path, returns defaults when missing, and round-trips coefficient edits + `geminiModel`/`fastModel`.

```ts
import { describe, it, expect } from 'vitest'
import { ConfigStore } from '@core/config'
import { tmpdir } from 'node:os'; import { join } from 'node:path'
const p = () => join(tmpdir(), `gk-${Math.random().toString(36).slice(2)}.json`)
describe('ConfigStore', () => {
  it('defaults when file missing', () => {
    const c = new ConfigStore(p()); expect(c.get().urgency.due).toBe(12)
    expect(c.get().gemini.model).toBe('gemini-2.5-pro')
  })
  it('persists coefficient edits', () => {
    const f = p(); const c = new ConfigStore(f); const cfg = c.get(); cfg.urgency.due = 20; c.save(cfg)
    expect(new ConfigStore(f).get().urgency.due).toBe(20)
  })
})
```

- [ ] **Step 2: Run to verify it fails** — `pnpm test tests/appconfig.test.ts` → FAIL.

- [ ] **Step 3: Implement** — add to `core/config.ts`:

```ts
import { readFileSync, writeFileSync, existsSync } from 'node:fs'
export interface AppConfig { urgency: UrgencyConfig; gemini: { model: string; fastModel: string } }
export const defaultAppConfig = (): AppConfig => ({ urgency: defaultUrgencyConfig(), gemini: { model: 'gemini-2.5-pro', fastModel: 'gemini-2.5-flash' } })
export class ConfigStore {
  constructor(private path: string) {}
  get(): AppConfig {
    if (!existsSync(this.path)) return defaultAppConfig()
    try { return { ...defaultAppConfig(), ...JSON.parse(readFileSync(this.path, 'utf8')) } }
    catch { return defaultAppConfig() }
  }
  save(c: AppConfig) { writeFileSync(this.path, JSON.stringify(c, null, 2)) }
}
```

- [ ] **Step 4: Run to verify it passes** — `pnpm test tests/appconfig.test.ts` → PASS.

- [ ] **Step 5: Commit** — `git add core/config.ts tests/appconfig.test.ts && git commit -m "feat(core): AppConfig store (coefficients + gemini settings)"`

### Task 5.2: IPC contract + main + preload

**Files:** Create `electron/ipc.ts`, `electron/main.ts`, `electron/preload.ts`, `src/gk.d.ts`

- [ ] **Step 1: Define the channel map** in `electron/ipc.ts` — one handler per Service method the UI needs, each validating args with zod, plus `config:get`/`config:save`. Construct `Service` with `SqliteStore(app.getPath('userData')/goalkeeper.db)` and `ConfigStore(userData/settings.json)`.

```ts
import { ipcMain, app } from 'electron'
import { join } from 'node:path'
import { SqliteStore } from '../core/store/sqlite'
import { Service } from '../core/service'
import { ConfigStore } from '../core/config'

export function registerIpc() {
  const cfg = new ConfigStore(join(app.getPath('userData'), 'settings.json'))
  const store = new SqliteStore(join(app.getPath('userData'), 'goalkeeper.db'))
  let svc = new Service(store, cfg.get().urgency)
  const h = (ch: string, fn: (...a: any[]) => any) => ipcMain.handle(ch, (_e, ...a) => fn(...a))

  h('goals:list', () => svc.listGoals())
  h('goals:add', (title, o) => svc.addGoal(title, o))
  h('goals:complete', (id) => svc.completeGoal(id))
  h('goals:delete', (id) => svc.deleteGoal(id))
  h('projects:list', (goalId) => svc.listProjects(goalId))
  h('projects:add', (title, o) => svc.addProject(title, o))
  h('projects:complete', (id) => svc.completeProject(id))
  h('projects:delete', (id) => svc.deleteProject(id))
  h('tasks:list', (projectId, status) => svc.listTasks(projectId, status))
  h('tasks:score', () => svc.score())
  h('tasks:ready', () => svc.readyTasks())
  h('tasks:add', (title, o) => svc.addTask(title, o))
  h('tasks:start', (seq) => svc.startTask(seq))
  h('tasks:complete', (seq) => svc.completeTask(seq))
  h('tasks:modify', (task) => svc.modifyTask(task))
  h('tasks:delete', (id) => svc.deleteTask(id))
  h('config:get', () => cfg.get())
  h('config:save', (c) => { cfg.save(c); svc = new Service(store, c.urgency) })
}
```

- [ ] **Step 2: Write `electron/preload.ts`** — expose `window.gk` mapping method names → `ipcRenderer.invoke`.

```ts
import { contextBridge, ipcRenderer } from 'electron'
const inv = (ch: string) => (...a: any[]) => ipcRenderer.invoke(ch, ...a)
contextBridge.exposeInMainWorld('gk', {
  listGoals: inv('goals:list'), addGoal: inv('goals:add'), completeGoal: inv('goals:complete'), deleteGoal: inv('goals:delete'),
  listProjects: inv('projects:list'), addProject: inv('projects:add'), completeProject: inv('projects:complete'), deleteProject: inv('projects:delete'),
  listTasks: inv('tasks:list'), score: inv('tasks:score'), ready: inv('tasks:ready'),
  addTask: inv('tasks:add'), startTask: inv('tasks:start'), completeTask: inv('tasks:complete'), modifyTask: inv('tasks:modify'), deleteTask: inv('tasks:delete'),
  getConfig: inv('config:get'), saveConfig: inv('config:save'),
})
```

- [ ] **Step 3: Write `electron/main.ts`** — frameless window (`frame: false`, `titleBarStyle: 'hidden'` on win/mac), `contextIsolation: true`, `nodeIntegration: false`, `preload`; call `registerIpc()`; load renderer (dev URL or built `index.html`).

```ts
import { app, BrowserWindow } from 'electron'
import { join } from 'node:path'
import { registerIpc } from './ipc'
function createWindow() {
  const win = new BrowserWindow({
    width: 1180, height: 780, frame: false, backgroundColor: '#1e1e2e',
    webPreferences: { preload: join(__dirname, '../preload/preload.js'), contextIsolation: true, nodeIntegration: false },
  })
  if (process.env.ELECTRON_RENDERER_URL) win.loadURL(process.env.ELECTRON_RENDERER_URL)
  else win.loadFile(join(__dirname, '../renderer/index.html'))
}
app.whenReady().then(() => { registerIpc(); createWindow()
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow() }) })
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit() })
```

- [ ] **Step 4: Write `src/gk.d.ts`** — declare `interface Window { gk: { ... } }` with the exact method signatures returning `Promise<...>` of the core types.

- [ ] **Step 5: Verify it builds** — Run: `pnpm build`; Expected: main/preload/renderer bundles emit with no type errors.

- [ ] **Step 6: Commit** — `git add electron src/gk.d.ts && git commit -m "feat(app): typed IPC bridge (main/preload/ipc)"`

---

## Phase 6 — Renderer foundation (React + Tailwind + Catppuccin)

### Task 6.1: Tailwind + Catppuccin theme + query client

**Files:** Create `src/index.html`, `src/main.tsx`, `src/App.tsx`, `src/theme/catppuccin.css`, `src/lib/queryClient.ts`

- [ ] **Step 1:** `src/index.html` with root div + module script `main.tsx`.
- [ ] **Step 2:** `src/theme/catppuccin.css` — CSS variables for Mocha (default) and Latte (`.light`), Tailwind `@import "tailwindcss";`, and semantic tokens (`--bg`, `--surface`, `--text`, `--mauve`, urgency ramp colors) mapped to Tailwind theme.
- [ ] **Step 3:** `src/lib/queryClient.ts` — a `QueryClient` with sensible defaults (`staleTime: 5s`).
- [ ] **Step 4:** `src/main.tsx` — mount `<App/>` inside `<QueryClientProvider>` + `<Toaster/>` (sonner), import theme css.
- [ ] **Step 5:** `src/App.tsx` — shell: `<TitleBar/>` + `<Sidebar/>` + `<main>` route outlet, defaulting to `<Dashboard/>`.
- [ ] **Step 6: Verify** — Run: `pnpm dev`; Expected: window opens showing the Catppuccin shell (empty sidebar + empty dashboard).
- [ ] **Step 7: Commit** — `git commit -am "feat(ui): renderer shell with Catppuccin theme + query client"`

### Task 6.2: Data hooks

**Files:** Create `src/hooks/useGk.ts`

- [ ] **Step 1:** Implement query hooks (`useGoals`, `useProjects(goalId)`, `useReady`, `useScore`, `useTasks(projectId,status)`) and mutation hooks (`useAddTask`, `useStartTask`, `useCompleteTask`, `useModifyTask`, `useDeleteTask`, and goal/project equivalents). Each mutation invalidates `['ready']`, `['score']`, `['tasks']`, `['goals']` as relevant and does **optimistic update** for start/complete (patch the cached task's `status`).
- [ ] **Step 2: Verify** — temporarily render `useReady().data?.length` in Dashboard; `pnpm dev` shows `0`.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): TanStack Query data + mutation hooks"`

---

## Phase 7 — Core UI (sidebar, dashboard, lists, forms)

### Task 7.1: TitleBar + Sidebar

**Files:** Create `src/components/TitleBar.tsx`, `src/components/Sidebar.tsx`

- [ ] **Step 1:** `TitleBar` — draggable region (`-webkit-app-region: drag`), app name, custom min/max/close buttons wired to `window` controls via a small IPC (`win:minimize/maximize/close` handlers added to `ipc.ts`).
- [ ] **Step 2:** `Sidebar` — nav items (Dashboard, Ready, Now, Groom) + Goals tree from `useGoals`/`useProjects`, with progress % per goal (done tasks / total under it), a `+ New goal` action. Selecting a node sets the active route/view (simple `useState` router in `App.tsx` or `react-router`).
- [ ] **Step 3: Verify** — `pnpm dev`; add a goal via a temporary button, see it appear in the sidebar.
- [ ] **Step 4: Commit** — `git commit -am "feat(ui): title bar + sidebar with goal tree"`

### Task 7.2: Task list + row + urgency badge

**Files:** Create `src/components/TaskList.tsx`, `src/components/TaskRow.tsx`, `src/components/UrgencyBadge.tsx`

- [ ] **Step 1:** `UrgencyBadge` — maps a score to a color band (blue < 4, peach 4–8, red > 8) with the number in JetBrains Mono.
- [ ] **Step 2:** `TaskRow` — title, seq, tags, due, urgency badge; start/done buttons; right-click context menu (Radix `ContextMenu`) → start/done/modify/set priority/delete wired to mutation hooks.
- [ ] **Step 3:** `TaskList` — virtualized (`@tanstack/react-virtual`) list of scored tasks; header with count + `List ⇄ Board` toggle (state lifted). Empty state.
- [ ] **Step 4: Verify** — `pnpm dev`; render `<TaskList>` in Ready view; add tasks, see them ranked with colored badges; start/done updates optimistically.
- [ ] **Step 5: Commit** — `git commit -am "feat(ui): task list, row, context menu, urgency badge"`

### Task 7.3: Task add/edit form

**Files:** Create `src/components/TaskForm.tsx`

- [ ] **Step 1:** Dialog form (react-hook-form + zod resolver reusing `taskSchema` subset) with title, project select, priority, due (date), estimate, tags (comma), dependencies (multi-select of tasks). Submit → `useAddTask`/`useModifyTask`.
- [ ] **Step 2: Verify** — add a task with a due date + priority; confirm urgency reflects it.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): task add/edit form"`

### Task 7.4: Dashboard + Ready/Goal/Project views

**Files:** Create `src/routes/Dashboard.tsx`, `ReadyView.tsx`, `GoalView.tsx`, `ProjectView.tsx`

- [ ] **Step 1:** `Dashboard` — greeting + stats (active/ready/overdue counts), the `NowPanel` (Phase 9) placeholder, a Ready mini-list, and goal-progress bars.
- [ ] **Step 2:** `ReadyView` = `<TaskList>` fed by `useReady`. `GoalView`/`ProjectView` = filtered `<TaskList>` + header actions (mark done, decompose button placeholder).
- [ ] **Step 3: Verify** — navigate via sidebar between all views.
- [ ] **Step 4: Commit** — `git commit -am "feat(ui): dashboard + ready/goal/project views"`

### Task 7.5: Board view + toggle

**Files:** Create `src/components/Board.tsx`

- [ ] **Step 1:** Three columns (Pending/Active/Done) from the current task set; `@dnd-kit` drag between columns calls `startTask`/`completeTask`/modify to set status. List⇄Board toggle swaps `<TaskList>`/`<Board>` for the same data.
- [ ] **Step 2: Verify** — drag a task Pending→Active→Done; state persists.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): kanban board with drag-to-status"`

### Task 7.6: Command palette

**Files:** Create `src/components/CommandPalette.tsx`

- [ ] **Step 1:** `cmdk` dialog on `⌘/Ctrl-K` with actions mapping to every CLI verb: add task/goal/project, start #seq, complete #seq, go to Dashboard/Ready/Now, run Groom/Tune, toggle theme.
- [ ] **Step 2: Verify** — `⌘K` → "Add task" opens the form; "Go to Ready" navigates.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): command palette"`

---

## Phase 8 — LLM judgment layer

Port `whatnow`/`groom`/`tune`/`decompose` and their string-coerced schemas; wire optional Gemini key via `safeStorage`.

### Task 8.1: Draft schemas + coercers (TDD)

**Files:** Create `core/llm/schemas.ts`, `tests/llm-schemas.test.ts`

- [ ] **Step 1: Write the failing test** — port `num`/`asInt`/`priority` coercion cases from `agents/schemas.py` (`"" → null`, `"7" → 7`, bad enum → `none`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `core/llm/schemas.ts` — zod schemas for `DraftTask/DraftProject/DraftPlan`, `WhatNowResult`, `GroomResult`(`DraftChangeOp`), `TuneResult`(`DraftCoeffDelta`) with all fields as strings/bools/arrays, plus `num/asInt/priority` coercers.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** — `git commit -am "feat(llm): draft schemas + coercers (parity with agents/schemas.py)"`

### Task 8.2: Gemini client + key storage

**Files:** Create `core/llm/client.ts`; add `secret:get/set` IPC handlers using `safeStorage`

- [ ] **Step 1:** `client.ts` — wraps `@google/genai` (`new GoogleGenAI({ apiKey })`), a `generateStructured(prompt, zodSchema, model)` helper using JSON response mode; throws a typed `NoApiKeyError` when key absent.
- [ ] **Step 2:** IPC `secret:set('geminiKey', value)` encrypts with `safeStorage.encryptString` → writes to `userData/secret.bin`; `secret:get` decrypts. Expose `setApiKey/getApiKeyStatus` on `window.gk`.
- [ ] **Step 3: Verify** — set a key in a temp Settings field; `getApiKeyStatus` returns `true`.
- [ ] **Step 4: Commit** — `git commit -am "feat(llm): gemini client + safeStorage-backed API key"`

### Task 8.3: The four judgment functions

**Files:** Create `core/llm/whatnow.ts`, `groom.ts`, `tune.ts`, `decompose.ts`; IPC handlers `llm:now/groom/tune/decompose`

- [ ] **Step 1:** Port each function's prompt + input shaping from the Python `judgment/` modules (read `whatnow.py`, `groom.py`, `tune.py`, `decompose.py`): build the same context (ready tasks / backlog / events+coeffs / goal), call `generateStructured`, return the parsed draft result. **No mutation** — return proposals only.
- [ ] **Step 2:** Add `llm:*` IPC handlers + `window.gk.runNow/runGroom/runTune/runDecompose`.
- [ ] **Step 3: Verify** — with a real key, `runNow(25,'medium')` returns a shortlist referencing real task seqs.
- [ ] **Step 4: Commit** — `git commit -am "feat(llm): whatnow/groom/tune/decompose (advisory, ported prompts)"`

### Task 8.4: Review panels (Accept/Reject)

**Files:** Create `src/components/panels/NowPanel.tsx`, `GroomSheet.tsx`, `TuneSheet.tsx`, `DecomposeSheet.tsx`

- [ ] **Step 1:** `NowPanel` — calls `runNow` with minutes+energy inputs; renders ranked shortlist with reasons + Start/Re-ask/Dismiss (Dashboard + Now view).
- [ ] **Step 2:** `GroomSheet` — lists proposed ops; each has Accept (applies the concrete mutation: split→create subtasks, set_deadline/set_priority/add_tag→modify, merge_duplicate→delete dup + note, mark_stale→tag) / Reject; sonner toast on apply.
- [ ] **Step 3:** `TuneSheet` — shows each coefficient delta old→new with reason; Accept per-delta writes to `AppConfig.urgency` via `saveConfig`.
- [ ] **Step 4:** `DecomposeSheet` — editable proposed project/task tree; Save creates them via mutations (resolving `depends_on` 1-based refs to real ids).
- [ ] **Step 5: Verify** — run each; accepting an op/delta/plan mutates state and re-scores.
- [ ] **Step 6: Commit** — `git commit -am "feat(ui): LLM review panels with per-item accept/reject"`

### Task 8.5: Settings screen

**Files:** Create `src/components/Settings.tsx`

- [ ] **Step 1:** Editable urgency coefficients (13 fields, save via `saveConfig`), theme toggle (Mocha/Latte), Gemini API key field (`setApiKey`, shows status), model names, DB path (read-only), and an "Import legacy data" button (Phase 10).
- [ ] **Step 2: Verify** — edit `due` coefficient, save, confirm ready ordering changes.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): settings (coefficients, theme, api key, models)"`

---

## Phase 9 — Wire the Now panel into the Dashboard

- [ ] **Step 1:** Replace the Dashboard `NowPanel` placeholder with the real component (Task 8.4). If no API key, show a "Add a Gemini key in Settings to enable suggestions" empty state.
- [ ] **Step 2: Verify** — Dashboard shows live suggestions with a key, graceful empty state without.
- [ ] **Step 3: Commit** — `git commit -am "feat(ui): live Now panel on dashboard"`

---

## Phase 10 — Data migration

### Task 10.1: Legacy importer (TDD)

**Files:** Create `core/migrate.ts`, `tests/migrate.test.ts`; IPC `data:import`

- [ ] **Step 1: Write the failing test** — build a legacy-shaped SQLite DB (the Python schema — a table of rows), run `importLegacy(legacyPath, store)`, assert goals/projects/tasks/events land in the new store with ids/seqs preserved.

> First inspect the Python `store/db.py` schema (`../GoalKeeper/src/goalkeeper/store/db.py`) to match table/column names exactly in the reader.

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `core/migrate.ts` — open the legacy DB read-only, read each table, validate rows through the zod schemas, insert via the new `Store`. Idempotent (skip ids already present).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5:** Add IPC `data:import(path)` + Settings button (file picker via `dialog.showOpenDialog`).
- [ ] **Step 6: Verify** — import the real `../GoalKeeper/.cache/goalkeeper.db`; the user's existing goals/tasks appear.
- [ ] **Step 7: Commit** — `git commit -am "feat(core): one-time legacy SQLite importer"`

---

## Phase 11 — Packaging

### Task 11.1: electron-builder config

**Files:** Create `electron-builder.yml`

- [ ] **Step 1:** Configure `appId`, `productName: GoalKeeper`, `files`, Linux targets `AppImage` + `deb` (category Utility), Windows target `nsis`, and `asarUnpack` for `better-sqlite3` native binary.

```yaml
appId: app.garageuniversity.goalkeeper
productName: GoalKeeper
directories: { output: dist }
files: ["out/**/*", "package.json"]
asarUnpack: ["**/*.node"]
linux: { target: [AppImage, deb], category: Utility }
win: { target: [nsis] }
nsis: { oneClick: false, allowToChangeInstallationDirectory: true }
```

- [ ] **Step 2: Build the Linux installers** — Run: `pnpm dist`; Expected: `dist/GoalKeeper-*.AppImage` and `.deb` produced.
- [ ] **Step 3: Smoke-run the AppImage** — Run: `chmod +x dist/*.AppImage && ./dist/*.AppImage`; Expected: app launches, DB in `~/.config/GoalKeeper/`.
- [ ] **Step 4: Commit** — `git commit -am "build: electron-builder config for Linux + Windows"`

### Task 11.2: Windows build via CI

**Files:** Create `.github/workflows/build.yml`

- [ ] **Step 1:** GitHub Actions matrix (`ubuntu-latest`, `windows-latest`) running `pnpm i && pnpm test && pnpm dist`, uploading artifacts. This is how the Windows `.exe` is produced (PyInstaller-free, so cross-target packaging is a native-module rebuild only).
- [ ] **Step 2: Verify** — push a branch; both jobs green; Windows NSIS artifact downloadable.
- [ ] **Step 3: Commit** — `git commit -am "ci: build AppImage/deb + Windows NSIS in matrix"`

---

## Phase 12 — Final polish

- [ ] **Step 1:** Loading skeletons for lists/panels; Framer Motion transitions on sheet/panel open and list reorder.
- [ ] **Step 2:** Keyboard shortcuts (`n` new task, `g` new goal, `/` focus search, `⌘K` palette) via a global handler.
- [ ] **Step 3:** Empty states everywhere (no goals, no tasks, no API key).
- [ ] **Step 4:** README with screenshots, install instructions per OS, and the "unsigned binary" note.
- [ ] **Step 5:** Run full suite `pnpm test` → all green; `pnpm dist` → installers build.
- [ ] **Step 6: Commit** — `git commit -am "polish: skeletons, motion, shortcuts, empty states, README"`

---

## Self-Review Notes

- **Spec coverage:** models/urgency/service/store (§3) → Phases 1–4; LLM layer + auth (§4) → Phase 8; UI blend + stack + components (§5) → Phases 6–7,9; data flow (§6) → Task 6.2; migration (§7) → Phase 10; packaging (§8) → Phase 11; testing incl. parity oracle (§9) → Phases 1–4 + Task 4.2. All covered.
- **Parity risk** (dates/rounding) is mitigated by Task 2.2 (ported unit tests) **and** Task 4.2 (golden cross-engine diff).
- **Open decisions** from the spec are resolved: Gemini API key (Phase 8), new sibling repo (Task 0.1), React (throughout).
- **Naming consistency:** `window.gk` method names in preload (Task 5.2) match the hooks (Task 6.2) and `gk.d.ts` (Task 5.2 Step 4). Service method names match between `core/service.ts` (4.1) and IPC handlers (5.2).

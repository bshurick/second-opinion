# Deep research optimization, Phase 5: persistence and incremental refresh

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Run the picker again cheaply. A refresh updates what is cheap — prices, screens, filing indexes — says exactly what is new, changed, reused or invalidated, and re-prices a model without agents; a deep rerun asks only for the roles whose evidence is missing or contradicted.

**Architecture:** `lib/second_opinion/resume.py` reads a case folder and says which research roles' evidence is present, current or contradicted, drawing on the ledger and the run history the case already keeps. `pick_refresh.py` is the run-level counterpart: it compares a saved run and its cases with the world as it is now (the filing index and the price) and either re-prices the model through `deep_run.py` with no agents or names the research that has to happen. Both read what is already on disk; neither schedules anything — scheduling stays the person's decision.

**Tech Stack:** Python 3 standard library, the existing package, pytest with injected fetches and clocks.

**Spec:** `docs/superpowers/specs/2026-12-09-deep-research-optimization-design.md` (§5 Frequent incremental runs).

## Global Constraints

- Nothing runs on a schedule: a refresh is a command the coordinator runs when the person asks.
- A price-only change re-prices through the valuation engine (`deep_run.py`) and never starts a research agent.
- A cache never hides a missing source: a case file that is absent is reported absent, and a ledger belief without a date counts as stale.
- The saved-pick re-check path (`picks.py check`) is unchanged; a refresh is a separate command.
- Tests inject the clock and every fetch; scripts keep the repository's contract.
- End every commit message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.

## Review Focus

| Input or condition | Expected behaviour | Test in |
|---|---|---|
| A new 10-Q filed since the valuation | The refresh names that finalist as research-needed, not price-only | Task 2 |
| A price move with no new filing | The model is re-priced and no role is dispatched | Task 2 |
| A case whose forensic findings are missing | Resume asks for the forensic role and reuses the rest | Task 1 |
| A ledger belief contradicted by a dated entry | Resume treats the roles that touch it as to-do | Task 1 |

---

### Task 1: What a deep rerun actually has to redo

**Files:**
- Create: `lib/second_opinion/resume.py`
- Create: `skills/valuation/scripts/deep_resume.py`
- Create: `tests/test_scripts_deep_resume.py`

**Interfaces:**
- Produces: `resume.state(case: Path) -> dict` reading `research/*.md`, `ledger.json`, `model.json` and `runs.json`:
  `{"roles": {"forensic": {"file", "present", "date"}, ...}, "todo": [roles], "reused": [roles],
   "contradicted": [belief ids], "model_digest", "last_run"}`. A role is `reused` when its findings file exists and no ledger belief it owns was contradicted after it was written; `todo` otherwise. `deep_resume.py --case DIR` prints it, with `{"case", "state", "flags"}` and `ROLES_MISSING` when a file is absent.
- The roles are the deep valuation's own: `forensic.md`, `segments.md`, `claims.md`, `industry.md`, `threads/*.md`.

- [ ] **Step 1: Write the failing tests** — a case with every findings file and no contradicted belief reuses all of them; a case missing `forensic.md` puts forensic in `todo`; a ledger belief marked contradicted after a role's file was written puts that role back in `todo`; a case with no `runs.json` is still reported, with `last_run` null.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement `resume.py` and the script.**
- [ ] **Step 4: Run the tests.**
- [ ] **Step 5: Commit.**

---

### Task 2: The run-level refresh

**Files:**
- Create: `skills/stock-screener/scripts/pick_refresh.py`
- Create: `tests/test_scripts_pick_refresh.py`

**Interfaces:**
- Produces: `pick_refresh.py --run DIR [--cases DIR] [--as-of DATE] [--price-move 0.05] [--repricing]`:
  - reads the run's `selection.json` and `gate.out.json`, and each finalist's case (`model.json`, `runs.json`, `ledger.json`);
  - asks the filing index (`edgar.submissions(cik)`) for filings after the case's last run date, and the price history for a move since the valuation price;
  - classifies each finalist: `research` (a new 10-K/10-Q/8-K Item 2.02, a contradicted high-stakes belief, or no model at all), `repricing` (only the price moved, beyond `--price-move`), or `current`;
  - with `--repricing`, re-runs `deep_run.py --case DIR --label refresh` for each `repricing` finalist — no agents — and reports the new verdict inputs;
  - prints `{"as_of", "new": [...], "changed": [...], "reused": [...], "invalidated": [...], "finalists": {SYM: {"status", "why", "last_run"}}, "flags": [...]}`.
- Flags: `NO_FILINGS` (the index was unreadable; nothing is called current), `NO_SELECTION`, `PRICES_UNAVAILABLE`.

- [ ] **Step 1: Write the failing tests** with injected `submissions` and price history: a new 10-Q puts a finalist in `research`; a price move alone puts it in `repricing` and re-prices it (the case's `runs.json` gains a `refresh` run); an unchanged finalist is `current` and `reused`; an unreadable filing index raises `NO_FILINGS` rather than declaring everything current.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.**
- [ ] **Step 5: Commit.**

---

### Task 3: Documents and version

**Files:** `skills/stock-screener/SKILL.md` and `skills/valuation/SKILL.md` (one step each: refresh and resume), `docs/scripts.md`, `docs/deep-research.md`, `CHANGELOG.md`, both manifests and `tests/test_version.py` (1.23.0).

- [ ] **Step 1: Document** that a refresh is asked for, never scheduled; what each of its four buckets means; and that a deep rerun may start from `deep_resume.py`'s `todo` rather than every role.
- [ ] **Step 2: Bump to 1.23.0** and write the changelog.
- [ ] **Step 3: Verify** the suite and lint.
- [ ] **Step 4: Commit.**

---

## Self-review notes

- **Coverage of the spec's §5.** Price-only updates and the refresh report → Task 2. Deep resume → Task 1. The persistent store and source-specific invalidation were Phase 3's Task 3 (manifests, freshness classes, hash-checked reads); this plan consumes it rather than repeating it. Scheduling stays a separate user decision, as the spec says, so nothing here adds a cron.
- **Unchanged on purpose:** `picks.py check` (the saved-pick re-check), the gate, and every budget.

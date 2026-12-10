# Deep research optimization, Phase 4: calibrated selection

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the quick readers' scores comparable across batches, keep the deterministic evidence they were scored against, and compare the selectors on identical candidates — without promoting one until the comparison says so.

**Architecture:** The prospect tests the scanners already ran are joined into `pool.json` and carried through the cards into the selection record, so a card's score sits beside the figures behind it. `pick_select.py` gains a selection preflight (the quick value's bear, central and bull cases as annual returns at today's price) and a compact comparison table over every shortlisted candidate. A new `pick_compare.py` evaluates the three selectors the spec names on the same stored candidates and reports their agreement, so a selector is promoted on evidence rather than assertion.

**Tech Stack:** Python 3 standard library, the existing package, pytest with frozen fixtures.

**Spec:** `docs/superpowers/specs/2026-12-09-deep-research-optimization-design.md` (§3 Candidate discovery and finalist selection).

## Global Constraints

- The current coordinator process stays the default selector: this phase adds evidence and a comparison, and promotes nothing on its own.
- The hard checks from Phase 1 are untouched: a levered name, a disagreeing card, a rescored card or an unsupported override is still exit 2.
- The preflight is a ranking aid, never a second gate: no candidate is dropped for failing it.
- No fixed override cap is imposed.
- Deterministic figures come from scripts; a joined prospect row is a test result with its counts and flags, never a score.
- Tests inject every fetch; scripts keep the repository's contract.
- End every commit message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.

## Review Focus

| Input or condition | Expected behaviour | Test in |
|---|---|---|
| A candidate the scanners found but no screen priced | Its prospect row is still joined, with no price hint invented | Task 1 |
| A quick value with no `irr_5y` (a bank, a REIT) | The preflight is null for it, and the candidate is not dropped | Task 2 |
| Two selectors that rank the same candidates differently | The comparison reports the disagreement, and neither is named the winner | Task 3 |
| A stored selection from an earlier version | The comparison skips it rather than crashing | Task 3 |

---

### Task 1: Carry the prospect tests into the pool and the cards

**Files:**
- Modify: `skills/stock-screener/scripts/pool.py` (join `context/*prospects.json` into each row), `skills/stock-screener/scripts/cards.py` (carry the row into `.data.json`)
- Test: `tests/test_scripts_pick_pool.py`, `tests/test_scripts_pick_cards.py`

**Interfaces:**
- Produces: a pool row gains `"prospects": {"tests": {...}, "tests_passed": N, "size_ok": bool, "flags": [...], "as_of": "<date>"}` for the candidates the scanners saved, and a card's `.data.json` carries the same object, so `pick_select.py` can record it in `features`.
- A candidate with no saved prospect row gets `"prospects": null`; nothing is invented.

- [ ] **Step 1: Write the failing tests** — a `context/prospects.json` row is joined by ticker (dash form), its counts and flags survive into the card's data file, and an unscanned candidate gets `null`.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement the join.** Read every `context/*prospects.json` (`{"as_of", "prospects": [...]}`), index by ticker, and attach by ticker.
- [ ] **Step 4: Run the pool and cards suites.**
- [ ] **Step 5: Commit.**

---

### Task 2: The selection preflight and the comparison table

**Files:**
- Modify: `skills/stock-screener/scripts/pick_select.py` (a `preflight` block per row, a `comparison` table in the output, `prospects` in `features`)
- Test: `tests/test_scripts_pick_select.py`

**Interfaces:**
- Produces: each row gains `"preflight": {"bear", "central", "bull"}` — the annual return at today's price for every quick-value case the data file holds (`quick_value.bear/base/bull` against `price`, `(v / p) ** (1 / 5) - 1`), null where a case is missing. `features` gains `prospects` (Task 1's object) and `preflight`.
- The printed output gains `"comparison": [{"ticker", "rank", "mechanical_rank", "price_score", "hint", "delta", "irr_5y", "preflight_central", "prospects_passed", "included"}]` — the one table the coordinator compares across batches.
- The preflight is recorded, never enforced: no candidate is excluded for it.

- [ ] **Step 1: Write the failing tests** — the preflight computes the three annual returns and is null for a bank without a quick value; the comparison table covers every candidate in rank order and names the included ones; a candidate whose preflight is null is still selectable.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement** the preflight and the comparison list; add both to the module docstring.
- [ ] **Step 4: Run the pick_select suite.**
- [ ] **Step 5: Commit.**

---

### Task 3: Compare the three selectors on identical candidates

**Files:**
- Create: `skills/stock-screener/scripts/pick_compare.py`
- Create: `tests/test_scripts_pick_compare.py`

**Interfaces:**
- Produces: `pick_compare.py --runs DIR[,DIR...] [--as-of DATE]` reads each run's `selection.json` and evaluates three selectors over the same candidate set: `coordinator` (the recorded `rank` order), `deterministic` (price score, then mechanical rank — the price-first baseline) and `evidence` (the recorded score adjusted by the evidence available: the preflight central return and the prospect tests, with the adjustment a fixed, documented weight). Reports per run, and pooled:
  - `agreement`: the three selectors' pairwise Spearman correlation over the candidates, and the Jaccard overlap of their top-N finalists.
  - `evidence`: how many finalists each selector's top-N shares with the coordinator's, and how many candidates each would have added that the coordinator passed on.
  - `flags`: `SMALL_SAMPLE` under five candidates, `NO_PREFLIGHT` when the runs predate the preflight.
- It names no winner: the docstring says the figures compare the selectors and that promoting one is a separate, measured decision.

- [ ] **Step 1: Write the failing tests** — three selectors over one fixture record produce the expected correlations and overlap; a record from before the preflight raises `NO_PREFLIGHT` rather than scoring it; fewer than five candidates raises `SMALL_SAMPLE`.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.**
- [ ] **Step 5: Commit.**

---

### Task 4: Documents and version

**Files:** `skills/stock-screener/SKILL.md` (step 11: the comparison table and the preflight), `docs/scripts.md`, `docs/deep-research.md`, `CHANGELOG.md`, both manifests and `tests/test_version.py` (1.22.0).

- [ ] **Step 1: Document** the joined prospect rows, the preflight as a ranking aid, the comparison table and `pick_compare.py`; say in `docs/deep-research.md` that no selector is promoted until the comparison has been run on data not used to tune it.
- [ ] **Step 2: Bump to 1.22.0** and write the changelog.
- [ ] **Step 3: Verify** the suite and lint.
- [ ] **Step 4: Commit.**

---

## Self-review notes

- **Coverage of the spec's §3.** Preserve deterministic evidence → Task 1. Calibrated selection's evidence table and preflight → Task 2. Selector comparison → Task 3. The **quick-read breadth experiment** ("deterministic pre-ranking then quick reads of a smaller shortlist") is **not** in this plan: it needs several runs measured before and after on the same universe, which the replay (Phase 2) and the comparison now make possible but which no test can settle. It is deferred to a decision after those measurements, and the coordinator's current 40-name read stays the default.
- **Unchanged on purpose:** the hard assembly checks, the leverage and diversity rules, the two-wave swap, and the absence of any override cap.

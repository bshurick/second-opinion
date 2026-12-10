# Deep research optimization, Phase 2: trustworthy evaluation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Make a historical screen and a pick's track record honest. A screen dated in the past sees only the filings filed by that date and the balance sheet of that date; its correlation is tie-aware; it is run over several dates with intervals; and every finalist — including the failures and a predetermined control sample — accumulates a forward record in a store separate from the picks.

**Architecture:** `screen.py` gains an `as_of` date that every EDGAR frame is filtered by (latest accession filed on or before it), so the same frozen inputs cannot change when a later filing arrives. `lookback.py` prices a past screen from that date's price, share count, debt and cash instead of projecting today's quote backwards, and runs one or many dates. Two new scripts add the evaluation surface: `pick_replay.py` compares two run folders on the metrics the spec names, and `pick_outcomes.py` keeps the forward store. Pure statistics move into `lib/second_opinion/ranks.py` so the tie-aware rule has one definition.

**Tech Stack:** Python 3 standard library, the existing `second_opinion` package, pytest with frozen fixtures and no network (every fetch is injected, as `lookback.run` already does with `quoter`/`history_of`).

**Spec:** `docs/superpowers/specs/2026-12-09-deep-research-optimization-design.md` (§2 Trustworthy evaluation, §5 of the acceptance criteria).

## Global Constraints

- SEC data continues through the existing fundamental-research scripts and the EDGAR library; no new fetch path.
- Tests use frozen data and no live network: a frame, a quote, a price history and a clock are always injected.
- Production scripts keep the repository's contract: one JSON object on stdout, `exit 2` with `{"error"}`, a docstring that starts with `Usage:` or describes stdin, a `__main__` guard, the executable bit.
- Personal identifiers stay out of requests, URLs, fixtures and documents.
- Existing screen behaviour is unchanged when `as_of` is absent; `screen.py`'s live path and every preset keep their current numbers.
- A historical result is never presented as an unbiased absolute-return estimate while delisted and acquired issuers are missing: the `SURVIVORSHIP` flag stays on every report.
- The forward store is separate from `picks.json` and the watchlist, records failures, and its control sample is chosen by a rule fixed before any outcome is seen.
- No claim of improved accuracy is printed anywhere; the reports accumulate evidence.
- Tolerances and seeds: bootstrap `reps=2000`, `seed=0`; a return is compared at 4 decimals; `SMALL_SAMPLE` stays 15.
- End every commit message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.
- Lint and test: `ruff check <changed files>`, `python -m pytest tests -q`.

## Review Focus

| Input or condition | Expected behaviour | Test in |
|---|---|---|
| A 10-Q filed after the screen date, carrying the same quarter's figures | The past screen's survivors and ranks do not move by one byte | Task 2 |
| A company with one quarter filed late, so the calendar quarter is missing | The screen uses the newest quarter that was actually on file that day, not a guessed one | Task 2 |
| A screen dated before a company's first earnings filing | The company is absent from that date's universe, not screened on later figures | Task 2 |
| Survivors whose forward returns are all identical | The rank correlation is undefined, never a perfect score | Task 1 |
| A past screen of a bank or a company with no Yahoo quote today | It is still priced from that date's own share count and balance sheet | Task 3 |
| A forward record whose symbol no longer has prices | It stays in the store, marked unobservable, and the report says how many | Task 6 |

---

### Task 1: Tie-aware ranks and intervals

**Files:**
- Create: `lib/second_opinion/ranks.py`
- Create: `tests/test_ranks.py`
- Modify: `skills/stock-screener/scripts/lookback.py:114-122` (`rank_correlation`)

**Interfaces:**
- Produces:
  ```python
  def average_ranks(values: list[float]) -> list[float]        # 1-based; ties share their mean position
  def spearman(x: list[float], y: list[float]) -> float | None  # None when n < 5 or either side has zero variance
  def bootstrap_ci(values: list[float], statistic=statistics.median, reps: int = 2000, seed: int = 0) -> tuple[float, float] | None
  ```
- `lookback.rank_correlation(returns)` keeps its signature and delegates to `ranks.spearman`.

- [ ] **Step 1: Write the failing tests** — constant vector → `spearman is None`; partially tied fixture equals a hand-computed tie-aware value; `average_ranks([10, 20, 20, 30]) == [1, 2.5, 2.5, 4]`; `bootstrap_ci` over a constant list is that constant and over a spread list brackets the median; `reps`/`seed` make it repeatable.
- [ ] **Step 2: Run it to watch it fail** (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `ranks.py`** (pure functions, no I/O).
- [ ] **Step 4: Run the tests to verify they pass.**
- [ ] **Step 5: Delegate `lookback.rank_correlation`** to `ranks.spearman` with the same argument order (screen rank best-first, so returns are negated on one side), and run `tests/test_scripts_lookback.py`.
- [ ] **Step 6: Commit.**

---

### Task 2: Point-in-time filings

**Files:**
- Modify: `skills/stock-screener/scripts/screen.py` (`_Frames`, `build_companies`, `coverage`, `quarter_periods`)
- Create: `tests/test_point_in_time.py`
- Modify: `tests/test_scripts_stock_screener.py` if a signature assertion moves

**Interfaces:**
- Produces: `_Frames(frame, keys, as_of=None)` and `build_companies(frame, years, quarters, names, as_of=None)`; `coverage(frame, years, as_of=None)`.
- `quarter_periods(today)` returns **three** candidate quarter pairs, newest first (a late filer no longer costs the screen its quarter).
- Consumes: frame rows with `cik`, `val`, `filed`, `accn`.

- [ ] **Step 1: Write the metamorphic tests** with a frozen frame factory (a dict `{(concept, period): [rows]}`) and a fixed screen date:
  - adding a row for the same period filed **after** the screen date leaves `build_companies(..., as_of=d)` byte-identical (`json.dumps` of the list);
  - two rows filed **before** it, the later one winning (restatement);
  - a row with no `filed` is only used when `as_of` is None;
  - `coverage(..., as_of=d)` counts only filings on or before `d`;
  - a company whose quarters were all filed after `d` gets no `quarter` block.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement the filter** — keep every row as `(value, filed, accn)`, and with `as_of` choose, per CIK, the row with the greatest `(filed, accn)` whose `filed <= as_of.isoformat()`; without `as_of`, today's behaviour (last row wins, as `_by_cik` does now).
- [ ] **Step 4: Run the tests to verify they pass**, then the whole screen suite: `python -m pytest tests/test_scripts_stock_screener.py tests/test_screen_math.py tests/test_scripts_lookback.py -q`. The live path must be unchanged (`as_of=None`).
- [ ] **Step 5: Commit.**

---

### Task 3: A past screen is priced from its own date

**Files:**
- Modify: `skills/stock-screener/scripts/lookback.py` (`run`, the module docstring)
- Test: `tests/test_scripts_lookback.py`

**Interfaces:**
- Consumes: `screen.build_companies(..., as_of=when)` (Task 2) and the bars `history_of` already fetches.
- Produces: each priced company's `market` is `{"market_cap", "enterprise_value", "price", "sector", "financial", "momentum", "ma200w_gap", "ma200w_slope"}` computed from **that date's** price and the frame's own `diluted_shares`, `balance.debt` and `balance.cash`. The Yahoo quote is used for `sector` only and its absence no longer drops the name.

- [ ] **Step 1: Write the failing tests** — a company priced from the screen date's close and share count, with debt and cash from the frames, and the same company still priced when `quoter` returns `None`; a screen whose `market_cap` differs from today's quote ratio.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement**: `as_of=when` into `build_companies`; compute `market_cap = start_close * shares`, `enterprise_value = market_cap + debt - cash`; keep the quote for `sector`; drop `APPROXIMATE_VALUE` and add a note that value, debt and cash are that date's figures.
- [ ] **Step 4: Run the lookback suite to verify it passes.**
- [ ] **Step 5: Commit.**

---

### Task 4: Walk-forward over several screen dates

**Files:**
- Modify: `skills/stock-screener/scripts/lookback.py` (`parser`, `run`, docstring)
- Test: `tests/test_scripts_lookback.py`

**Interfaces:**
- Produces: `--from-year Y --to-year Z` (inclusive; `--year Y` still runs one). Output gains `periods: [<one period's screen_date, survivors, summary, coverage>]`, a pooled `summary` with `rank_correlation_ci`, `beat_benchmark_share_ci`, and `coverage: {periods, screen_dates, priced_of_universe}`. `ONE_PERIOD` is raised only when one period runs.
- Every period uses the same rule for which companies are eligible (frame membership on its own date), and the report says so.

- [ ] **Step 1: Write the failing tests** with an injected frame and history: three periods produce three `periods` entries and a pooled summary; a single `--year` still produces `periods` of length 1 with `ONE_PERIOD`; the intervals come from `ranks.bootstrap_ci` on the per-period figures.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement** by extracting the single-period body into `_one_period(...)` and looping.
- [ ] **Step 4: Run the lookback suite.**
- [ ] **Step 5: Commit.**

---

### Task 5: Frozen-pack replay

**Files:**
- Create: `skills/stock-screener/scripts/pick_replay.py`
- Create: `tests/test_scripts_pick_replay.py`

**Interfaces:**
- Produces: `pick_replay.py --old DIR --new DIR [--as-of YYYY-MM-DD] [--meta FILE] [--meta-new FILE]` — an engineering comparison of two run folders, no network. Prints `{"old", "new", "measures": {...}, "agreement": {...}, "flags": [...]}`:
  - `measures`: per side `searches` (from each `budget.json`: used per role and total), `roles_missing` (from `pick-notes.json`/`pick.json`), `dated_evidence` (evidence items with a source and a date, per industry, theme and candidate), `selection` (finalists and size), `gate` (pass/pass_flagged/fail counts), `valuations_per_pass`, `agents`, `wall_seconds`, `tokens` (the last three only from `--meta`, else null).
  - `agreement`: `finalists_shared` (Jaccard), `rank_stability` (`ranks.spearman` over shared candidates by mechanical rank), `verdict_changes`.
  - Flags: `NO_META` (counts that need the session's own record), `BUDGET_MISSING`, `SELECTION_MISSING`.
- The replay is an engineering comparison, not an investment backtest: the docstring says so and the page is not part of it.

- [ ] **Step 1: Write the failing tests**: two fixture run folders differing in searches, a missing role and one finalist swapped → the measures and the agreement figures are the expected ones; a folder without `budget.json` raises `BUDGET_MISSING` rather than crashing.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement** (reuse `scripts_util`-style loading in tests; the script itself reads JSON only).
- [ ] **Step 4: Run the tests to verify they pass.**
- [ ] **Step 5: Commit.**

---

### Task 6: The forward outcome store

**Files:**
- Create: `lib/second_opinion/outcomes.py`
- Create: `skills/stock-screener/scripts/pick_outcomes.py`
- Create: `tests/test_scripts_pick_outcomes.py`

**Interfaces:**
- Produces: `outcomes.py` over `<data dir>/outcomes.json` (`{"version": 1, "records": [...]}`), with `load()`, `save(book)`, `add(book, record) -> bool` (idempotent on `id`), and `open_records(book, as_of, every_days=30)`.
- A record: `{"id", "added", "symbol", "kind": "finalist"|"control", "verdict", "price", "scenarios": {"central": {"name", "irr", "value"}, "worst": {...}, "best": {...}}, "horizon", "model_digest", "observations": [{"as_of", "total_return", "benchmark_return", "days"}]}`.
- `pick_outcomes.py add --run DIR [--cases DIR] [--controls 3] [--as-of DATE]`: every gate result (pass, pass_flagged **and** fail) becomes a `finalist` record, read from the case's `returns.out.json` and `model.out.json`; the control sample is the first `--controls` excluded selection rows by their recorded `mechanical_rank` — a rule fixed at add time. Prices come from one batched history call at the add date.
- `pick_outcomes.py update [--as-of DATE] [--every-days 30]`: appends an observation (total return from adjusted closes, benchmark return, days elapsed) to every open record whose symbol has prices; a symbol without prices is left open and counted.
- `pick_outcomes.py report [--as-of DATE]`: at one, three and five years (whichever the elapsed time reaches) `{"window_years", "records", "realized_vs_central", "realized_vs_worst", "realized_vs_best", "envelope_share", "benchmark_excess", "by_verdict", "selected_vs_control"}`, with `coverage` (recorded, observed, unobservable) and a `SMALL_SAMPLE` flag below 15. The reply wording says these accumulate evidence and claim no accuracy improvement.

- [ ] **Step 1: Write the failing tests**: `add` writes a record for a failing finalist and for a control chosen by mechanical rank (never by outcome); adding twice is idempotent; `update` with an injected history writes one observation per record and leaves an unpriceable one open; `report` at one year computes the error against the central scenario and the envelope share on a hand-computed fixture; the store is not `picks.json`.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement `outcomes.py`** (the `ledger.py` store pattern) **and `pick_outcomes.py`** with `history=` injected like `lookback.run`.
- [ ] **Step 4: Run the tests to verify they pass.**
- [ ] **Step 5: Commit.**

---

### Task 7: Documents and version

**Files:**
- Modify: `skills/stock-screener/SKILL.md` (scripts table, exit rows, the re-check/report steps), `docs/scripts.md`, `docs/deep-research.md`, `CHANGELOG.md`, `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (1.20.0), `tests/test_version.py`

- [ ] **Step 1: Document** `lookback.py`'s multi-period output and point-in-time sources, `pick_replay.py` and `pick_outcomes.py` in the same one-row form as their neighbours; one line in `docs/deep-research.md` that a pick's record accumulates from the day it was valued, failures included.
- [ ] **Step 2: Bump to 1.20.0** in both manifests, the checklist test and the changelog.
- [ ] **Step 3: Full verification**: `python -m pytest tests -q` and lint the changed files.
- [ ] **Step 4: Commit.**

---

## Self-review notes

- **Coverage of the spec's §2.** Point-in-time reconstruction → Tasks 2 and 3. Ranking statistics and walk-forward → Tasks 1 and 4. Frozen-pack replay → Task 5. Forward outcome records → Task 6. The historical security master (ticker changes, delisted names) is **not** in this plan: it needs a vendor or a delisted-price source, which the spec defers to "whether a vendor is needed later". `SURVIVORSHIP` therefore stays on every report, and the report explicitly does not claim an unbiased absolute return.
- **Unchanged on purpose.** The live screen path (`as_of=None`), every preset and its criteria, `screen_math`, the picker's own flow, and the re-check path.
- **Tests never touch the network**: the frame, the clock, the quote, the price history and the benchmark are all injected.

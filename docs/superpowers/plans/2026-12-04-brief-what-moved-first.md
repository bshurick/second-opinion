# Brief: What Moved First — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The brief page leads with what changed today. It adds each account's day change, ranks Movers by dollars with funds included, and puts the change cards above the "what you own" cards.

**Architecture:**
- `summary.py` (pure math) gains per-account day change and dollar-ranked movers.
- `snapshot.py` skips news for proxy-priced movers.
- `render_brief.py` reorders its template and redraws the Accounts and Movers cards.
- No new files.

**Tech Stack:** Python 3 standard library, pytest, and the inline page JavaScript in `render_brief.py` (the shared `FA`/`F` helpers).

**Spec:** `docs/superpowers/specs/2026-12-04-brief-what-moved-first-design.md`

## Global Constraints

- No section is removed from the page. Only the order and the Accounts and Movers content change.
- An estimated figure (one that comes from a proxy ETF) always carries an "est." marker on the page.
- The movers cap stays `_TOP_MOVERS` (3) per side.
- No "since last brief" deltas, no tile changes and no section headings.
- Version 1.18.4, with a CHANGELOG entry in the repo's style (`brief page: …` bullets).
- Page text and docs follow the skill's writing rules: plain words, sentence case and no advice verbs.

## Review Focus

1. **A symbol held in two accounts.** Each account's day change uses its own units, and the account figures sum to `totals.day_change` within rounding. Task 1 tests this.
2. **An account whose positions all lack quotes** (for example a `--no-quotes` run). Its `day_change` is null and the page shows "—", not $0.00. Task 1 and Task 3 test this.
3. **An account holding only cash or a money-market fund.** It shows `0.00`, not null. Task 1 tests this.
4. **An older saved snapshot with no `accounts[].day_change`.** `render_brief.py` still renders, and the Accounts rows fall back to "—". Task 3 tests this.
5. **A day where every mover is a fund.** The page still renders, and a fund mover shows "est." with no "no dated story" line under it, because no news was fetched for it. Task 2 and Task 3 test this.

---

### Task 1: Per-account day change in `summary.py`

**Files:**
- Modify: `skills/portfolio-analysis/scripts/summary.py`. Docstring account row (~line 91). Per-account loop (~616–700). Position loop (~728–770). `account_rows` construction.
- Test: `tests/test_scripts_snapshot.py`, which already holds the `run_summary` tests.

**Interfaces:**
- Produces: each `accounts[]` row gains:
  - `day_change`: money or `None`
  - `day_change_pct`: ratio or `None`
  - `day_change_estimated`: bool
- Task 3 reads these three keys.

- [ ] **Step 1: Write failing tests.** Use the `run_summary` params shape from `test_summary_no_partial_quotes_flag_when_the_uncovered_share_rounds_to_nothing`.
  - `test_summary_account_day_change_splits_a_shared_symbol`:
    - Account a holds AAPL 10 units. Account b holds AAPL 30 units plus SPAXX 1000 units at $1.00.
    - The AAPL quote is `{"price": 110.0, "previous_close": 100.0}`.
    - Assert a's `day_change == 100.0` and b's `day_change == 300.0`.
    - Assert the sum of the account figures equals `totals["day_change"]`.
    - Assert a's `day_change_pct == pytest.approx(0.10)` and both rows have `day_change_estimated is False`.
  - `test_summary_cash_only_account_day_change_is_zero`:
    - An account with SPAXX only, quoted at `{"price": 1.0, "previous_close": 1.0}`, plus a $50 cash balance.
    - Assert `day_change == 0.0`.
  - `test_summary_unquoted_account_day_change_is_none`:
    - An account whose positions have no quotes.
    - Assert `day_change is None`, `day_change_pct is None` and `day_change_estimated is False`.
  - `test_summary_proxied_account_day_change_is_estimated`:
    - A position whose quote carries `"proxy": "VOO"` and `day_change_pct`.
    - Assert `day_change_estimated is True`.
- [ ] **Step 2: Run the tests and check they fail.** Run `pytest tests/test_scripts_snapshot.py -k "account_day_change" -v`. Expect a KeyError on `day_change`.
- [ ] **Step 3: Implement.**
  - In the per-account loop, record `(symbol, units)` per account.
  - In the position loop, keep a per-unit move for each symbol: `price − prev` on the `previous_close` path, or `price − price/(1+pct_in)` on the pct path. Also record whether the symbol was proxied.
  - After that loop, for each account:
    - `day_change` = Σ units × per-unit move over its symbols that have a move.
    - `covered` = Σ units × price over those same symbols.
    - `day_change_pct` = `day_change / (covered − day_change)` when that denominator is > 0.
    - `None` when no symbol in the account has a move.
  - Settled cash does not move. A cash-only account with a $1.00/$1.00 money-fund quote gets `0.0`, through the normal path.
  - An account with no positions but a cash balance also gets `0.0`.
  - Round with `_money` and `_ratio`. Document the three keys in the docstring's account row.
- [ ] **Step 4: Run the tests and check they pass.** Run `pytest tests/test_scripts_snapshot.py -v`. Expect all of them to pass, existing tests included.
- [ ] **Step 5: Commit.** Use the message `summary: day change per account`.

### Task 2: Movers by dollars, funds included, no news for estimated movers

**Files:**
- Modify: `skills/portfolio-analysis/scripts/summary.py`, the movers block (~1153–1167) and `_mover` (~537).
- Modify: `skills/portfolio-analysis/scripts/snapshot.py:502-515`, the news fetch.
- Test: `tests/test_scripts_snapshot.py`.

**Interfaces:**
- Produces:
  - `movers.up` is sorted by `day_change` descending, and `movers.down` ascending. Ties go by symbol.
  - Each mover row adds `day_change_proxy` (str) only when set.
  - `news` has no key for a proxied mover.

- [ ] **Step 1: Write failing tests.**
  - Replace `test_snapshot_leaves_estimated_funds_out_of_the_movers` with `test_snapshot_ranks_movers_by_dollars_with_estimated_funds`. Use the `_proxy_quote_setup` fixture.
    - QBN5 (10 × $400) gets a proxy move larger in dollars than AAPL's.
    - Assert `[m["symbol"] for m in out["movers"]["up"]][0] == "QBN5"` and that its row has `day_change_proxy == "VOO"`.
  - Add `test_summary_movers_rank_by_dollars_not_percent`:
    - X is $100 and up 10% (+$10). Y is $10,000 and up 1% (+$100).
    - Assert that `up` lists Y before X.
  - Add `test_snapshot_fetches_no_news_for_an_estimated_mover`:
    - Monkeypatch `market.recent_news` to record its calls.
    - Run without `--no-news`.
    - Assert that "QBN5" is not among the calls and not in `out["news"]`.
- [ ] **Step 2: Run the tests and check they fail.** Run `pytest tests/test_scripts_snapshot.py -k "movers or news" -v`.
- [ ] **Step 3: Implement.**
  - Drop the `"day_change_proxy" not in p` filter.
  - Filter on `day_change is not None`. Sort `ups` where `day_change > 0`, by `(-day_change, symbol)`, and `downs` where `day_change < 0`, by `(day_change, symbol)`.
  - `_mover` copies `day_change_proxy` when present.
  - In `snapshot.py`, build `mover_symbols` from movers without `day_change_proxy`.
  - Update the comment above the movers block and the `movers` docstring line ("by day_change").
- [ ] **Step 4: Run the tests and check they pass.** Run `pytest tests/test_scripts_snapshot.py tests/test_scripts_brief.py -v`.
- [ ] **Step 5: Commit.** Use the message `summary: movers ranked by dollars, estimated funds included without news`.

### Task 3: Page order, Accounts with the day's move, Movers marked est.

**Files:**
- Modify: `skills/portfolio-analysis/scripts/render_brief.py`. Template (~54–79). PERF_CARD insertion (~493). Accounts JS (~223–226). Movers JS (~323–345). Help text (~369, ~378).
- Test: `tests/test_render_brief_history.py`. Add pairs to `LATER_CHANGES` and update the order assertion at line 124.
- Test: `tests/test_output.py`. Re-sign the digest only if it fails on a shared constant this task changed.

**Interfaces:**
- Consumes:
  - From Task 1: `accounts[].day_change`, `day_change_pct` and `day_change_estimated`.
  - From Task 2: `movers.*[].day_change_proxy`.

- [ ] **Step 1: Write failing tests** in `tests/test_render_brief_history.py`.
  - `test_change_cards_come_before_what_you_own`. With history, the `id` order in the HTML is: `tiles` < `headlines-card` < `accounts-card` < `movers-card` < `events-card` < `alloc-card` < `sector-card` < `holdings-card` < `perf-card` < `compare-card` < `flags-section`. Replace the line-124 assertion with this one.
  - `test_accounts_card_leads_with_day_change`. Render `SNAP` with `accounts[0]` given `day_change=-366.86`, `day_change_pct=-0.0024` and `day_change_estimated=True`. Assert that the HTML contains the subtitle "How each account moved today, with its value and share of the total." The rows are drawn by JavaScript, so instead of searching the HTML for the rendered row, follow this file's existing JS assertions: the account bar's text expression must reference `a.day_change` and the literal `est.`.
  - `test_accounts_card_renders_an_old_snapshot_without_day_change`. Render `SNAP` with the three keys removed, and check it exits without error. The text expression falls back to `'—'` (assert that literal is in the accounts expression).
  - `test_movers_mark_estimated_rows`. The movers JS references `m.day_change_proxy` and `est.`, and it skips the "no dated story" line when `m.day_change_proxy` is set.
- [ ] **Step 2: Run the tests and check they fail.** Run `pytest tests/test_render_brief_history.py -v`.
- [ ] **Step 3: Implement.**
  - **Template order.** First the tiles, then `{{SUMMARY}}`, then grid2 [Headlines | Accounts]. Below that, Movers and then Events. Then grid2 [Allocation | Sectors], Holdings, compare and flags.
  - **PERF_CARD.** Insert it after the closing `</section>` of `holdings-card`, not before `events-card`.
  - **Accounts text.**
    - The bar's `text` is the signed day change in dollars and percent (`F.moneyS(a.day_change)` and `F.pct(a.day_change_pct, 2, true)`), with ` est.` when `a.day_change_estimated`. Then ` · ` and `F.money(a.total_value, 0)` and `F.pct(a.weight)` in the muted class. Use `'—'` when `day_change` is not a number.
    - The bar length stays the weight.
    - Use the new subtitle.
    - Help lead: "How each account moved today, then its value and share of everything you hold. An est. marks a move partly estimated from a public fund that tracks the same index."
  - **Movers.**
    - Sort `mv` by `day_change`, not `day_change_pct`, and scale the bars by `Math.abs(day_change)`.
    - Append ` est.` to the numbers when `m.day_change_proxy` is set.
    - Skip the news list for those rows.
    - Subtitle: "The holdings that moved your total most today, in dollars, with the newest dated story for each stock."
    - Help lead: "by dollar change".
  - **`LATER_CHANGES`.** Append a pair for every template and JS edit, so the byte-identity test keeps passing.
- [ ] **Step 4: Run the tests and check they pass.**
  - Run `pytest tests/test_render_brief_history.py tests/test_page_layout.py tests/test_page_help.py tests/test_output.py -v`.
  - If `test_output.py` reports a digest change, check that the change is one this task made, then update the digest the way commit 52cc4bd did.
- [ ] **Step 5: Render today's real snapshot by eye.**
  - Run `python3 skills/portfolio-analysis/scripts/render_brief.py --in <scratchpad>/snapshot.json --out <scratchpad>/check.html`.
  - Expect exit 0.
  - Old snapshot: the Accounts rows show "—" for the day.
- [ ] **Step 6: Commit.** Use the message `brief page: what moved comes first; accounts show the day's move`.

### Task 4: Docs, version, full run

**Files:**
- Modify: `skills/portfolio-analysis/SKILL.md`. Markdown fallback Accounts columns: add Day after Account. Movers line: "symbol (day $, day %), ranked by dollars; est. on estimated funds".
- Modify: `skills/portfolio-analysis/references/how-figures-are-built.md:13`. Change "and they stay out of the movers" to "and they join the movers marked as estimated, with no news fetched".
- Modify: `skills/portfolio-analysis/references/how-figures-are-built.md:~98`. Give the new page order and the per-account day change.
- Modify: `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, version `1.18.4`.
- Modify: `CHANGELOG.md`, a new `## 1.18.4` section with three bullets: accounts day change, movers by dollars, page order.
- Modify: `tests/test_version.py`, only if it pins the number.

- [ ] **Step 1: Make the doc, version and changelog edits.**
- [ ] **Step 2: Run the full suite.** Run `pytest -q`. Expect all tests to pass.
- [ ] **Step 3: Commit.** Use the message `Brief page: accounts show the day's move, movers by dollars with funds, what moved first (1.18.4)`.

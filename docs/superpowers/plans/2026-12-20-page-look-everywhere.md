# Edges, chat and live prices on every page: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every rendered page opens from the local live app with chat, carries kind-of-card edges, and seven price-led pages tick.

**Architecture:** The page toolkit gains `data-edge` classes and `FA.livePrice`. The live server gains a generic `page` kind whose events carry raw quotes; renderers do their own arithmetic in `draw()`. A `live_server.py show` subcommand gives every skill one delivery step with a static fallback.

**Tech Stack:** Python 3.10+, stdlib HTTP server, inline JS/CSS, pytest, headless Chrome DOM tests (`tests/page_dom.py`).

**Spec:** `docs/superpowers/specs/2026-12-20-page-look-everywhere-design.md`

## Global Constraints

- Edges: analysis `var(--s1)` blue, news `var(--warn)` amber, both `box-shadow:inset 3px 0 0`, shown on static and live pages.
- Live/fixed edges (green/grey) unchanged: live pages, session only; never applied to a card with `data-edge`.
- Page names match `^[a-z][a-z0-9_-]{0,31}$`; `stream`, `register`, `chat` reserved; `market`, `brief` keep their kinds.
- Every live-app failure falls back to the artifact flow; `show` exits 0 for url, static mode and failure, 2 for bad arguments.
- Skill files: body under 500 lines, prose lines ≤ 400 characters.
- Plugin version 1.27.0 in both manifests, `tests/test_version.py`, and a `## 1.27.0` changelog entry.

## Review Focus

- A static artifact (no live layer) with `data-live` cells must draw build-time figures: `FA.livePrice` falls back when `DATA.live_quotes` is absent. Test in Task 2.
- A quote with no usable price (null, 0, missing) must leave the build-time figure. Test in Task 2.
- A `page` page registered with no input and no symbols must still serve and chat. Test in Task 3.
- A page built on an earlier day keeps chat while its ticking freezes. Test in Task 3.
- Two pages sharing a symbol poll it once. Test in Task 3.

---

### Task 1: Kind-of-card edges in the toolkit

**Files:**
- Modify: `lib/second_opinion/page.py` (CSS, JS `FA`/`PAGE.bind`, `LIVE_JS` edge pass)
- Modify: `lib/second_opinion/summary_card.py:259` (summary card markup)
- Test: `tests/test_page_edges.py` (new)

**Interfaces:**
- Produces: markup contract `data-edge="analysis" | "news"` on any `.card`; classes `edge-analysis`, `edge-news` added at bind.

- [ ] Step 1: Write failing tests: `test_render_marks_analysis_and_news_edges` (render a page with one `data-edge="analysis"` card, one `data-edge="news"` card, one plain card; in Chrome, classes `edge-analysis`, `edge-news`, none); `test_summary_card_is_analysis` (`summary_card` output carries `data-edge="analysis"`); `test_live_pass_leaves_edged_cards` (live document in session event: edged card gets no `is-live`/`is-fixed`).
- [ ] Step 2: Run `python3 -m pytest tests/test_page_edges.py -q`; expect FAIL.
- [ ] Step 3: Add CSS `.edge-analysis{box-shadow:inset 3px 0 0 var(--s1)}.edge-news{box-shadow:inset 3px 0 0 var(--warn)}`; replace `.summary-card{border-left:3px solid var(--s1)}` with margin only; in `PAGE.bind` add the classes from `data-edge`; summary card gets `data-edge="analysis"`; `LIVE_JS` edge pass selector excludes `[data-edge]`; `headlines-card` gets `data-edge="news"` in `render_brief.py` and the pass keeps it amber through `is-news` only when no `data-edge`.
- [ ] Step 4: Run tests; PASS. Run `tests/test_page_live.py tests/test_page_layout.py`; PASS.
- [ ] Step 5: Commit `page: kind-of-card edges on every page`.

### Task 2: Raw-quote ticks in the live layer and `FA.livePrice`

**Files:**
- Modify: `lib/second_opinion/page.py` (`FA`, `LIVE_JS.flush`)
- Test: `tests/test_page_edges.py` (live-price tests)

**Interfaces:**
- Produces: `FA.livePrice(sym: string, fallback: number) -> number` — `DATA.live_quotes[sym].price` when a finite number > 0, else `fallback`. `LIVE_JS` merges `ev.derived.quotes` into `window.DATA.live_quotes` before `PAGE.draw()`.

- [ ] Step 1: Failing tests: `test_live_price_falls_back_without_quotes`, `test_live_price_ignores_unusable_quote` (price null, 0), `test_live_event_quotes_redraw` (a page whose draw writes `FA.livePrice('AAPL', 100)` into a `data-live` cell shows 101 after `LIVE.apply({phase:'session', quotes:{AAPL:{price:101}}, derived:{quotes:{AAPL:{price:101}}}, t:...})`).
- [ ] Step 2: Run; FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run; PASS.
- [ ] Step 5: Commit `page: FA.livePrice and raw-quote ticks`.

### Task 3: Generic `page` kind on the live server

**Files:**
- Modify: `lib/second_opinion/live/server.py` (`Page.kind`, `_load`, `tick`, `_page`, register route)
- Test: `tests/test_live_server.py`

**Interfaces:**
- Consumes: Task 2's event shape.
- Produces: `Page(name, fragment_path, "page", input_path: Path | None, built_at, ..., symbols: list[str] = [])`; register body keys `kind:"page"`, optional `input_path`, `symbols`, `built_at`. Event for a `page` page: `{"t","phase","frozen","source","quotes","derived":{"quotes":{...}}}`.

- [ ] Step 1: Failing tests: `test_generic_page_ticks_its_symbols` (session: event has quotes for its symbols, `derived.quotes`); `test_generic_page_without_symbols_serves_and_chats` (no input, no symbols: GET serves the doc with the chat bar; chat page has `input_paths` = fragment only); `test_generic_page_off_session_polls_nothing`; `test_generic_page_from_earlier_day_keeps_chat` (frozen stream, chat route still answers); `test_shared_symbol_polled_once` (market page and generic page both need `^GSPC`: one entry in the polled union).
- [ ] Step 2: Run; FAIL.
- [ ] Step 3: Implement; register route builds `Page` for `kind == "page"` with `built_at` from the body or now.
- [ ] Step 4: Run `tests/test_live_server.py tests/test_live_chat.py`; PASS.
- [ ] Step 5: Commit `live: generic page kind with raw-quote ticks`.

### Task 4: `ensure` for any page, and `show`

**Files:**
- Modify: `skills/get-started/scripts/live_server.py`
- Modify: `skills/get-started/SKILL.md` (script block), `docs/scripts.md`
- Test: `tests/test_scripts_live_server.py`

**Interfaces:**
- Consumes: Task 3 register body.
- Produces: CLI `ensure --page NAME=FRAGMENT [--input NAME=JSON] [--live NAME=SYM,SYM]`; `show` same arguments plus `--no-open`, prints `{"url":{NAME:URL},...}` or `{"static":true,"why":STR}`.

- [ ] Step 1: Failing tests: `test_ensure_generic_page` (name `valuation-aapl`, served); `test_ensure_rejects_bad_name` (`Bad Name` exit 2); `test_show_static_mode` (settings `pages.mode static` → `{"static": true, "why": "pages.mode is static"}`, no server); `test_show_live` (url printed); `test_show_falls_back_on_failure` (monkeypatched `_start` raising `ApiError` → static with its message, exit 0).
- [ ] Step 2: Run; FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run; PASS.
- [ ] Step 5: Commit `live_server: any page name, and show with static fallback`.

### Task 5: Skills deliver every page through `show`

**Files:**
- Modify: each `skills/*/SKILL.md` whose steps publish a page with the Artifact tool, except market-analysis and portfolio-analysis brief flow (already live): dividend-income, fixed-income, fundamental-research, options, personal-finance, portfolio-plan, real-estate, retirement, risk-analysis, spending, stock-screener, tax-aware, trade-review, trading, valuation, portfolio-analysis deep review.
- Test: `tests/test_skills_structure.py`

**Interfaces:**
- Consumes: Task 4 `show`.

- [ ] Step 1: Failing test `test_page_skills_deliver_through_show`: every skill SKILL.md that names a `render*.py` script also names `live_server.py" show`.
- [ ] Step 2: Run; FAIL.
- [ ] Step 3: Replace each publish step with: run `show --page NAME=PAGE.html --input NAME=RESULT.json [--live NAME=SYMS]`; on `url` give it as the page link and skip the Artifact tool; on `static` publish as before and say why in one line. Page names and `--live` symbols per skill as in the spec table.
- [ ] Step 4: Run `tests/test_skills_structure.py`; PASS.
- [ ] Step 5: Commit `skills: deliver every page through the live app`.

### Task 6: Live valuation and deep valuation pages

**Files:**
- Modify: `skills/valuation/scripts/render.py`, `skills/valuation/scripts/render_deep.py`
- Test: `tests/test_scripts_valuation_render.py`, new DOM test in the same file

- [ ] Step 1: Failing tests: with `DATA.live_quotes = {SYM:{price:P}}`, the price cell and gap-to-fair-value cells use P; without, the build-time price; cards holding them carry `data-live-card`; the deep page's narrative cards carry `data-edge="analysis"`.
- [ ] Step 2-4: Implement via `FA.livePrice`; run; PASS.
- [ ] Step 5: Commit `valuation: live price and gap to fair value`.

### Task 7: Live deep pick and screener candidates

**Files:** `skills/stock-screener/scripts/render_pick.py`, `skills/stock-screener/scripts/render.py`; tests alongside existing screener render tests.

- [ ] Steps as Task 6: price and gap to fair value tick; thesis cards `data-edge="analysis"`. Commit `stock-screener: live price on pick and candidates`.

### Task 8: Live trading and options pages

**Files:** `skills/trading/scripts/render.py`, `skills/options/scripts/render.py`; tests alongside.

- [ ] Steps as Task 6: last/underlying price and distance to each level, strike and breakeven tick. Commit `trading, options: live price against levels`.

### Task 9: Live portfolio plan

**Files:** `skills/portfolio-plan/scripts/render.py`; tests alongside.

- [ ] Steps as Task 6: holding value = units × live price, weight and drift recomputed over the plan's total; cash rows fixed. Commit `portfolio-plan: live holding values and drift`.

### Task 10: Analysis edges on remaining write-up cards, release

**Files:** renderers with write-up cards (`render_review.py`, `render_case.py`, `render_plans.py`, `render_decisions.py`), `CHANGELOG.md`, manifests, `tests/test_version.py`.

- [ ] Step 1: Mark write-up cards `data-edge="analysis"`; extend their render tests to assert it.
- [ ] Step 2: Version 1.27.0, changelog entry.
- [ ] Step 3: Full suite `python3 -m pytest tests -q`; all pass.
- [ ] Step 4: Commit `Edges, chat and live prices on every page (1.27.0)`.

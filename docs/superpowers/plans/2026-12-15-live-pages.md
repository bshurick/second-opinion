# Live Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web app that serves the Market Flows and Brief pages and ticks their prices, and every number built from them, every 15 s during the US session, behind a `pages.mode` setting whose default (`static`) leaves today's claude.ai flow untouched.

**Architecture:** A stdlib `ThreadingHTTPServer` on 127.0.0.1 holds the last rendered fragment and the data each page was built from. One poller thread fetches quotes (E*Trade real-time via the existing hub, Yahoo otherwise), reruns the same summary code `brief.py` uses (and a small tile rebuild for Market Flows), and streams the replaced `window.DATA` blocks over server-sent events. The page swaps those blocks into `window.DATA`, calls its renderer's repeatable `draw()`, and animates the `data-live` cells whose value changed.

**Tech Stack:** Python 3 standard library (`http.server`, `threading`, `zoneinfo`), yfinance (already a dependency), vanilla JS in `page.py`'s toolkit, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-live-pages-design.md`

## Global Constraints

- No new entries in `requirements.txt`; server is standard library only.
- Server binds `127.0.0.1` only. A random token (from `secrets.token_urlsafe(16)`) is generated at each start, is the first path segment of every URL, and every request without it gets 404.
- Nothing about the server survives a restart: no token or registry on disk beyond the pid/port/token state file `ensure` needs to find a running server.
- Market session: 09:30–16:00 America/New_York on NYSE trading days. Held stocks and cash indices poll every 15 s only in the session; never before 09:30 or after 16:00.
- Outside the session (until stop), only Market tiles that trade then poll, every 60 s: `BTC-USD`, `DX-Y.NYB`, `GC=F`, `CL=F`, `^VIX`, `^VIX3M`.
- Server exits at 20:00 New York time even with tabs open, and after 30 minutes with no connected page outside the session.
- A page built on an earlier New York date than today's is served frozen with no ticks and the banner text: `Built <Mon D>. Run the brief (or market analysis) to go live again.`
- Day change is always regular session vs prior official close. E*Trade fields used are only those `map_quotes` reads today.
- Quotes are best-effort: never start an E*Trade login from the server (`etrade.quote` already returns None on an unusable token).
- Status bar copy: `Live · E*Trade real-time + Yahoo`, `Delayed · Yahoo`, `Market closed · last tick <h:mm AM>`, `Disconnected, retrying`, `Server stopped. Run the brief to restart.` (after 3 failed reconnects). Headline card: `Analysis written <h:mm AM>; prices live`. Brief status bar also shows `Holdings as of <Mon D h:mm AM>`.
- Animation: number tween ~400 ms, green/red flash ~800 ms, both off under `prefers-reduced-motion`.
- `pages.mode` is `live` | `static`, default `static`. Static renders contain no live script.
- Writing rules in SKILL.md text follow the repo's existing style (plain words, no "should/recommend/advise/suggest" about financial actions).

## Review Focus

1. **A modal or chart open when a tick arrives** (a person reading a holding's chart): the redraw must not close it or reset its range. Test in Task 7.
2. **A holding with no live quote at all** (401(k) trust, delisted symbol, Yahoo miss): it keeps its last price and its proxy-based day change; totals still add up. Test in Task 5.
3. **E*Trade token lapses mid-session**: the next tick falls back to Yahoo, status bar flips to `Delayed · Yahoo`, no login prompt. Test in Task 6.
4. **Two skill runs the same day** (brief re-run at noon): `ensure` replaces the registered page and its input on the running server; open tabs get the new build on reconnect. Test in Task 8.
5. **A NYSE holiday or a weekend** run: the page opens as `Market closed`, polls nothing but the off-session set. Test in Task 2 (clock) and Task 6 (poller).

---

## File Structure

| File | Responsibility |
|---|---|
| `lib/second_opinion/settings.py` (modify) | `pages.mode` key and default |
| `lib/second_opinion/live/__init__.py` (create) | package marker |
| `lib/second_opinion/live/clock.py` (create) | New York session phases, NYSE holidays 2026–2027, stop time |
| `lib/second_opinion/market.py` (modify) | `previous_closes`, `live_quotes` |
| `skills/portfolio-analysis/scripts/snapshot.py` (modify) | `--keep-input PATH` writes the summary input |
| `lib/second_opinion/live/derive.py` (create) | `brief_derived`, `market_base`, `market_derived` |
| `lib/second_opinion/live/server.py` (create) | registry, routes, SSE, poller, lifetime |
| `lib/second_opinion/page.py` (modify) | draw/bind contract, `LIVE_JS`, `live_document()` |
| `skills/market-analysis/scripts/render.py` (modify) | split script into bind + draw, `data-live` marks |
| `skills/portfolio-analysis/scripts/render_brief.py` (modify) | same |
| `skills/get-started/scripts/live_server.py` (create) | CLI: `ensure`, `status`, `stop` |
| `skills/*/SKILL.md`, `CHANGELOG.md`, `.claude-plugin/*.json` (modify) | live branch in skill steps, setting, release 1.25.0 |

---

### Task 1: `pages.mode` setting

**Files:**
- Modify: `lib/second_opinion/settings.py` (DEFAULTS ~line 44, KEYS ~line 254, dotted list ~line 330)
- Test: `tests/test_settings.py` (existing file; add tests)

**Interfaces:**
- Produces: `settings.pages_mode() -> str` returning `"live"` or `"static"`; key `pages.mode` settable via `settings.py set pages.mode live`.

- [ ] **Step 1: Write the failing tests**

```python
def test_pages_mode_defaults_to_static(tmp_path, monkeypatch):
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path))
    assert settings.pages_mode() == "static"

def test_pages_mode_set_live_and_reject_other(tmp_path, monkeypatch):
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path))
    # use the module's existing set path the other key tests use
    set_key("pages.mode", "LIVE")
    assert settings.pages_mode() == "live"
    with pytest.raises(InvalidInput):
        set_key("pages.mode", "stream")
```

(`set_key` is whatever helper the existing settings tests use to call the `set` path; reuse it.)

- [ ] **Step 2: Run** `pytest tests/test_settings.py -k pages_mode -v` — expect FAIL (no key).
- [ ] **Step 3: Implement.** `DEFAULTS["pages"] = {"mode": "static"}`; `KEYS["pages.mode"] = Key(_d("pages","mode"), "Pages: mode", "live serves pages from a local app whose prices update during the session; static publishes them as today", _choice(("live","static")))`; add `"pages"` to the dotted list; `pages_mode()` mirrors `depth()`.
- [ ] **Step 4: Run** the settings tests and `tests/test_version.py` — PASS.
- [ ] **Step 5: Commit** `feat(settings): pages.mode live|static, default static`

---

### Task 2: Market clock

**Files:**
- Create: `lib/second_opinion/live/__init__.py`, `lib/second_opinion/live/clock.py`
- Test: `tests/test_live_clock.py`

**Interfaces:**
- Produces:
  - `NY = ZoneInfo("America/New_York")`
  - `phase(now: datetime) -> Literal["session", "off", "stop"]`: `session` 09:30 ≤ t < 16:00 on a trading day; `stop` at or after 20:00 any day; `off` otherwise.
  - `is_trading_day(d: date) -> bool` (weekday and not in `NYSE_HOLIDAYS`)
  - `session_date(now: datetime) -> date` (New York calendar date)
  - `NYSE_HOLIDAYS: frozenset[date]` for 2026 and 2027 (full closures only).

- [ ] **Step 1: Write the failing tests**

```python
from datetime import datetime, date
from second_opinion.live import clock
ny = clock.NY

def test_session_bounds():
    assert clock.phase(datetime(2026,12,15,9,29,59,tzinfo=ny)) == "off"
    assert clock.phase(datetime(2026,12,15,9,30,tzinfo=ny)) == "session"
    assert clock.phase(datetime(2026,12,15,15,59,59,tzinfo=ny)) == "session"
    assert clock.phase(datetime(2026,12,15,16,0,tzinfo=ny)) == "off"
    assert clock.phase(datetime(2026,12,15,20,0,tzinfo=ny)) == "stop"

def test_weekend_and_holiday_are_off():
    assert clock.phase(datetime(2026,12,19,11,0,tzinfo=ny)) == "off"   # Saturday
    assert clock.phase(datetime(2026,12,25,11,0,tzinfo=ny)) == "off"   # Christmas
    assert not clock.is_trading_day(date(2027,1,1))

def test_utc_input_converted():
    from datetime import timezone
    assert clock.phase(datetime(2026,12,15,15,0,tzinfo=timezone.utc)) == "session"  # 10:00 NY
    assert clock.session_date(datetime(2026,12,16,3,0,tzinfo=timezone.utc)) == date(2026,12,15)
```

- [ ] **Step 2: Run** `pytest tests/test_live_clock.py -v` — FAIL (module missing).
- [ ] **Step 3: Implement** `clock.py` with the signatures above.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(live): New York session clock with NYSE holidays`

---

### Task 3: Live quotes

**Files:**
- Modify: `lib/second_opinion/market.py` (beside `day_changes`, ~line 508)
- Test: `tests/test_market_live_quotes.py` (fake `_yf` the way `tests/test_scripts_market.py` does)

**Interfaces:**
- Produces:
  - `previous_closes(symbols: list[str], today: date) -> dict[str, float]`: one batched `download(period="7d", interval="1d")`; the last non-null close dated before `today` per symbol.
  - `live_quotes(symbols: list[str], hub: Any, prev: dict[str, float]) -> dict[str, dict]`: each value `{"price": float, "previous_close": float, "change_pct": float, "source": "etrade"|"yahoo", "realtime": bool, "as_of": iso str}`. Direct hub quotes first (`_direct_quotes`, `realtime` from the row); the rest from ONE `download(period="1d", interval="1m", prepost=False)` taking the last non-null close and its bar time as `as_of`; `previous_close` from `prev`. A symbol with no price or no previous close is omitted.

Why a new path: `day_changes` reads daily bars, and during the session Yahoo's in-progress daily row has a NaN close that `_closes` drops, so `day_changes` returns yesterday's close as "price".

- [ ] **Step 1: Write the failing tests**
  - `test_previous_closes_skips_todays_row`: fake daily frame with rows 12-12, 12-14, 12-15 (NaN); `today=date(2026,12,15)` → value is the 12-14 close.
  - `test_live_quotes_uses_last_minute_bar`: fake 1m frame for `^GSPC` with last non-null close 6990.0 at 10:15 → `price == 6990.0`, `previous_close == prev["^GSPC"]`, `change_pct == round((6990/prev - 1)*100, 4)`, `source == "yahoo"`, `realtime is False`.
  - `test_live_quotes_prefers_hub`: fake hub returning `{"symbol":"ADBE","price":400,"previous_close":395,"source":"etrade","realtime":True}` → ADBE not in the Yahoo download symbol list; `realtime is True`.
  - `test_live_quotes_hub_none_falls_back`: hub whose `quote` returns None → all from Yahoo, no exception.
  - `test_live_quotes_omits_unpriced`: a symbol absent from the frame is absent from the result.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** the two functions.
- [ ] **Step 4: Run** the new tests plus `tests/test_scripts_market.py` — PASS.
- [ ] **Step 5: Commit** `feat(market): intraday live_quotes and previous_closes`

---

### Task 4: Snapshot keeps its summary input

**Files:**
- Modify: `skills/portfolio-analysis/scripts/snapshot.py` (`build`, ~line 380–540)
- Test: `tests/test_scripts_snapshot.py` (existing; add)

**Interfaces:**
- Produces: `--keep-input PATH` flag. When given, `build` writes JSON `{"built_at": out["as_of"], "params": params, "proxies": {code: proxy}}` to PATH right after `run_summary(params)`, where `params` is the exact dict passed to `run_summary` and `proxies` maps each proxied holding (quotes entries carrying `"proxy"`) to its ETF. `brief.py --no-headlines` already passes unknown args through to `snapshot.build`; no change there.

- [ ] **Step 1: Write the failing test** `test_keep_input_writes_summary_params`: run the existing fake-hub snapshot fixture with `--keep-input tmp/si.json`; assert the file loads, `summary.run_summary(saved["params"])["totals"] == out["totals"]` (minus keys snapshot adds after), and `saved["built_at"] == out["as_of"]`. Add one fixture holding with a proxy quote and assert it appears in `saved["proxies"]`.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** (write with `page.write`-style mkdir; a write failure appends flag `LIVE_INPUT_UNAVAILABLE` and does not fail the snapshot).
- [ ] **Step 4: Run** `pytest tests/test_scripts_snapshot.py -v` — PASS.
- [ ] **Step 5: Commit** `feat(snapshot): --keep-input saves the summary input for the live app`

---

### Task 5: Derived numbers from live quotes

**Files:**
- Create: `lib/second_opinion/live/derive.py`
- Test: `tests/test_live_derive.py`

**Interfaces:**
- Consumes: Task 3 quote dicts; Task 4 keep-input file.
- Produces:
  - `BRIEF_KEYS = ("totals","accounts","positions","top_holdings","concentration","sector_weights","sector_exposure","asset_classes","allocation","movers")`
  - `brief_derived(kept: dict, quotes: dict[str, dict]) -> dict`: deep-copies `kept["params"]`; for each quoted held symbol sets `params["quotes"][sym] = {"price": q["price"], "previous_close": q["previous_close"]}`; for each `code, etf in kept["proxies"]` with `etf` quoted sets `{"day_change_pct": q["price"]/q["previous_close"] - 1, "proxy": etf}`; leaves unquoted entries as they were; runs `summary.run_summary` (loaded by path as `brief._load_snapshot_module` does) and returns `{k: result[k] for k in BRIEF_KEYS if k in result}`.
  - `brief_symbols(kept: dict) -> list[str]`: held symbols plus proxy ETFs.
  - `market_base(indices: dict) -> dict[str, dict]`: per symbol across `indices`, `sectors`, `rates`, `macro`: `{"prev": last/(1+day/100), "week_base": last/(1+week/100)}` (skip rows with null fields).
  - `market_derived(indices: dict, base: dict, quotes: dict) -> dict`: returns `{"indices": [...], "sectors": [...], "rates": [...], "macro": {...}, "spreads": {...}}` with `last`, `day_change_pct` (vs `quotes[sym]["previous_close"]`), `week_change_pct` (vs `base[sym]["week_base"]`) replaced for quoted rows, 4 dp; spreads `10y_13w`, `5y_13w`, `30y_5y`, `30y_13w` recomputed from the rates rows' `last`, 3 dp. Trend, history, holdings and all other keys untouched.

- [ ] **Step 1: Write the failing tests**
  - `test_brief_parity_at_build_prices`: build `kept` from a fixture; feed quotes equal to the fixture's own prices → `brief_derived(...)["totals"] == run_summary(params)["totals"]`.
  - `test_brief_price_moves_totals_and_weights`: raise one stock's price 10% → its `market_value` up 10%, `totals.total_value` up by units×Δ, weights still sum to 1 within 1e-9, mover order reflects the new `day_change_pct`.
  - `test_brief_proxy_holding_uses_live_etf`: 401(k) trust with proxy VOO; VOO quote +1% → that position's `day_change_pct == 0.01` (summary's convention) and `day_change_proxy == "VOO"`.
  - `test_brief_unquoted_holding_keeps_build_values` (Review Focus 2): a held symbol absent from quotes keeps its build price and day change; totals still equal the sum of positions plus cash.
  - `test_market_derived_day_week_and_spreads`: `^GSPC` last 6984.58, day −1.1547, week −3.2947; quote price 7000 with previous_close 7066.17 → `day_change_pct == round((7000/7066.17-1)*100,4)`, `week_change_pct == round((7000/base["^GSPC"]["week_base"]-1)*100,4)`; `^TNX` 4.90 and `^IRX` 4.26 → `spreads["10y_13w"] == 0.64`.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(live): derive Brief and Market numbers from live quotes`

---

### Task 6: Live server

**Files:**
- Create: `lib/second_opinion/live/server.py`
- Test: `tests/test_live_server.py` (start the server on port 0 in a thread; injected clock and quote function)

**Interfaces:**
- Consumes: `clock.phase/session_date` (Task 2), `market.live_quotes/previous_closes` (Task 3), `derive.*` (Task 5), `page.live_document` (Task 7; until then a stub returning the fragment).
- Produces:
  - `class Page: name: str; fragment_path: Path; kind: Literal["market","brief"]; input_path: Path; built_at: datetime`
  - `class LiveApp(token: str, now: Callable[[], datetime], quotes: Callable[[list[str], dict], dict], hub_loader: Callable[[], Any])` with `register(page: Page) -> None` (replaces a page of the same name), `tick() -> dict[str, dict]` (one poll: returns the SSE event per page name), `should_stop() -> bool`, `serve(port: int = 8765) -> ThreadingHTTPServer` (falls back to port 0 when 8765 is taken).
  - Routes, all under `/<token>/`: `GET /` index; `GET /market`, `GET /brief` → `page.live_document(...)`; `GET /stream?page=NAME` → `text/event-stream`, one `data:` JSON per tick; `POST /register` (JSON `Page` fields, used by `ensure` on a running server).
  - SSE event: `{"t": iso, "phase": "session"|"off", "frozen": bool, "source": "live"|"delayed", "quotes": {...}, "derived": {...}}`. `source` is `"live"` when any held quote has `realtime: true`.
  - Poll sets: session → all symbols of all registered pages (`derive.brief_symbols` ∪ market row symbols) every 15 s; off → only the off-session set (Global Constraints) every 60 s, market pages only; frozen pages (built on an earlier `session_date`) never polled, their stream sends one event with `frozen: true`.
  - `hub_loader` is called on every poll (`router.try_load`), so a morning E*Trade login is picked up without restart.
  - `previous_closes` fetched once per `session_date` and cached.

- [ ] **Step 1: Write the failing tests**
  - `test_requests_without_token_404` and `test_binds_localhost_only` (`server.server_address[0] == "127.0.0.1"`).
  - `test_session_tick_streams_derived`: clock 10:00 NY trading day, fake quotes → SSE event has `phase "session"`, `derived.totals` for brief, `derived.indices` for market.
  - `test_off_session_polls_only_off_set`: clock 17:00 → quote fn called with a subset of the off-session symbols; brief page gets no new event.
  - `test_frozen_page_never_polled`: page `built_at` previous day → one event `frozen: true`, quote fn never called for it.
  - `test_token_lapse_flips_to_delayed` (Review Focus 3): tick 1 quotes `realtime True`, tick 2 hub_loader returns hub whose quote returns None → event `source == "delayed"`; no exception.
  - `test_weekend_off` (Review Focus 5): Saturday 11:00 → `phase "off"`, brief not polled.
  - `test_stop_at_20_and_idle`: 20:00 → `should_stop()`; 17:00 with no stream connected for 30 min (advance injected clock) → `should_stop()`; 11:00 session with none connected → not stopped.
  - `test_register_replaces_page` (Review Focus 4): register `brief` twice with different input files → next tick uses the second input.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** One poller thread; per-stream queues; handler threads block on their queue with a 25 s heartbeat comment line (`: ping`).
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(live): local quote server with SSE and market-clock lifetime`

---

### Task 7: Page live layer and renderer split

**Files:**
- Modify: `lib/second_opinion/page.py` (`render`, `standalone`; add `LIVE_JS`, `live_document`)
- Modify: `skills/market-analysis/scripts/render.py`, `skills/portfolio-analysis/scripts/render_brief.py`
- Test: `tests/test_page_live.py` (uses `tests/page_dom.py` headless Chrome audit, skipped when Chrome is absent as the existing DOM tests do)

**Interfaces:**
- Produces:
  - Renderer contract: each page script defines `window.PAGE = {bind(), draw()}`; `bind()` runs once (document listeners, modals); `draw()` rebuilds every card from `window.DATA` and is safe to call repeatedly. The existing top-level script ends with `PAGE.bind(); PAGE.draw();`. Static output is otherwise unchanged.
  - Live cells: `data-live="SYM"` plus `data-field="last|day|week|price|value|total|day_change"` on index tiles, rates/macro tiles, the S&P stat tile, every position row's price/value/day cells, account totals and the portfolio total.
  - `page.live_document(fragment: str, *, stream_url: str, built_at: str, holdings_as_of: str | None) -> str`: `standalone(fragment)` plus a status bar element and `<script>LIVE_JS</script>` appended before `</body>`. `render()` never includes `LIVE_JS`.
  - `LIVE_JS`: opens `EventSource(stream_url)`; on event, snapshots each `[data-live]` cell's text, assigns `event.derived` keys into `window.DATA` (Market: `indices`, `sectors`, `rates`, `macro`, `spreads` under `DATA.indices`), calls `PAGE.draw()`, then for cells whose text changed tweens from old to new number and adds class `tick-up`/`tick-down` for 800 ms. A cell whose quote has `realtime: false` gets a small `delayed` mark; one whose quote `as_of` is older than three poll windows (45 s in session, 180 s off) gets class `stale` (greyed). If a modal or chart range is open, defers `draw()` until it closes (latest event wins). Writes the status bar and headline stamp copy from Global Constraints; after 3 failed reconnects closes the source and shows the stopped text.

- [ ] **Step 1: Write the failing tests**
  - `test_static_render_has_no_live_script`: render both pages from fixtures → `"EventSource" not in html`.
  - `test_draw_is_idempotent`: audit page, call `PAGE.draw()` twice → same `document.body.innerHTML` and same count of document-level click handlers (count via a wrapped `addEventListener` injected before scripts).
  - `test_live_markers_cover_tiles_and_positions`: every index tile and every position row has a `[data-live]` cell.
  - `test_live_event_updates_and_flashes`: `live_document` page; dispatch a synthetic event with S&P `last` raised → tile text changes, cell gains `tick-up`.
  - `test_open_modal_survives_tick` (Review Focus 1): open a holding's chart modal, dispatch event → modal still open and its range button state unchanged; closing it applies the deferred draw.
  - `test_delayed_and_stale_marks`: event with a `realtime: false` quote → its cell shows `delayed`; with `as_of` 60 s old in session → cell has class `stale`.
  - `test_frozen_banner`: event `frozen: true` → banner text `Built Dec 14. Run the brief (or market analysis) to go live again.`
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** the split in both renderers, then `LIVE_JS` and `live_document`.
- [ ] **Step 4: Run** the new tests plus the existing render tests for both pages — PASS.
- [ ] **Step 5: Commit** `feat(page): repeatable draw, live cells and the live layer`

---

### Task 8: `live_server.py` CLI

**Files:**
- Create: `skills/get-started/scripts/live_server.py`
- Test: `tests/test_scripts_live_server.py`

**Interfaces:**
- Consumes: `LiveApp` (Task 6).
- Produces:
  - `live_server.py ensure --page market=FRAGMENT --market-input INDICES.json` and/or `--page brief=FRAGMENT --brief-input KEEP.json [--no-open]`: if `data_dir/live/server.json` names a live pid whose `/<token>/` answers, POSTs `/register` for each page; else spawns `python live_server.py serve` detached (`start_new_session=True`, stdout/stderr to `data_dir/live/server.log`) and waits up to 5 s for `server.json`. Opens the first page URL unless `--no-open`. Prints `{"url": {"market": ..., "brief": ...}, "pid", "port", "started": bool}`.
  - `live_server.py serve` (internal): builds `LiveApp`, writes `server.json` `{pid, port, token}` (mode 0600), runs until `should_stop()`, removes `server.json` on exit.
  - `live_server.py status` → `{"running": bool, "pid", "port", "pages"}`; `stop` → sends SIGTERM to the recorded pid only.
  - Exit codes: 0; 2 bad args or missing input file; 5 server failed to start within 5 s.

- [ ] **Step 1: Write the failing tests**
  - `test_ensure_starts_then_reuses` (Review Focus 4): first `ensure` → `started True`; second with a new brief input → `started False`, same port, the server serves the new fragment.
  - `test_ensure_rejects_missing_input` → exit 2.
  - `test_stop_only_recorded_pid`: `stop` with a stale `server.json` whose pid is not running → exits 0, removes the file, signals nothing.
  - `test_state_file_permissions` → `0o600`.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(get-started): live_server.py ensure/status/stop`

---

### Task 9: Skill steps, settings flow and release

**Files:**
- Modify: `skills/market-analysis/SKILL.md` (Flows and positioning steps 6–9, Reply format, Scripts table)
- Modify: `skills/portfolio-analysis/SKILL.md` (brief steps ~line 210–216, page reply ~line 359)
- Modify: `skills/get-started/SKILL.md` (settings section near `replies.pages`, ~line 250)
- Modify: `CHANGELOG.md`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` → `1.25.0`
- Test: `tests/test_version.py` (existing), any SKILL.md lint tests the repo runs (`pytest -q` whole suite)

**Interfaces:**
- Consumes: `settings.py get pages.mode`, `snapshot.py --keep-input` (via `brief.py`), `live_server.py ensure`.

- [ ] **Step 1: Edit market-analysis SKILL.md.** After render: read `pages.mode`. `live`: run `live_server.py ensure --page market=DIR/market.html --market-input DIR/indices.json`, skip `get_artifact`/publish, reply with `url.market` where the artifact link goes, and `for_you` follows the rule for an owner-only page (the local app is visible only on this Mac). `static`: unchanged.
- [ ] **Step 2: Edit portfolio-analysis SKILL.md.** In live mode the brief runs with `--keep-input DIR/brief-input.json` and ends with `live_server.py ensure --page brief=DIR/portfolio-snapshot.html --brief-input DIR/brief-input.json`. State that holdings are from the read time shown on the page and only prices are live.
- [ ] **Step 3: Edit get-started SKILL.md.** Offer `settings.py set pages.mode live|static` beside `replies.pages`, with one line on what live does and that it runs only on this Mac.
- [ ] **Step 4: CHANGELOG `## 1.25.0`** entry naming the setting, the local app, the scripts and flags; bump both manifests.
- [ ] **Step 5: Run** `pytest -q` — all PASS.
- [ ] **Step 6: Manual check during a session:** `settings.py set pages.mode live`, run the brief and market analysis, confirm both pages tick, a lapsed E*Trade token shows `Delayed · Yahoo`, and the server is gone after 20:00.
- [ ] **Step 7: Commit** `feat: live pages (1.25.0)`

# Live pages: a local app that ticks the Market Flows and Brief pages

Date: 2026-12-15
Status: for approval (builder check done)

## Intent

During a trading day the Market Flows page (market-analysis `render.py`) and the
portfolio Brief page (portfolio-analysis `render_brief.py`) go stale the moment
they are published: every number is fixed when the skill runs. The person wants
the prices and the numbers built from them to move on their own, the way finance
sites do, with numbers that tick up and down with animation. Real time is the
goal; a refresh every few minutes is still an improvement.

The person does not need this inside claude.ai. A claude.ai page cannot fetch
from Yahoo or E*Trade (its content security policy blocks other hosts), so the
live pages move out of claude.ai into a local web app on the Mac, opened in the
normal browser.

## Goals

- Index levels, rates, commodities, currency, crypto and VIX on Market Flows
  update during market hours.
- On the Brief, each held position's price and day change update, and the
  numbers derived from them (position market value, account totals, portfolio
  total, day change in dollars and percent) are recomputed from live prices.
- Changed numbers animate: a brief tick (count to the new value, flash green up
  or red down).
- Held stocks use E*Trade's real-time quotes when the daily E*Trade login is
  valid; everything else, and holdings when the login has lapsed, uses Yahoo.
- The page says how fresh its numbers are: a "live" or "delayed" marker, the
  time of the last tick, and "analysis written HH:MM" on the headline card.
- A setting chooses live (the local app) or static (today's behaviour: render
  and publish to claude.ai). Static keeps working exactly as now.

## Non-goals

- Recomputing the analysis on each tick. The headline card, positioning (CFTC,
  weekly), ETF flows (daily), money-fund cash (weekly), trend gaps (weekly),
  sector holdings and the 1-year history charts stay as of the last build.
- Live updates inside claude.ai artifacts, on a phone, or anywhere off this
  Mac. The server binds to 127.0.0.1 only.
- Streaming quotes (websockets to a market-data vendor) or paid data. Polling
  Yahoo and E*Trade is the source.
- Order entry, alerts or notifications from the live page.
- Other skills' pages. Only Market Flows and the Brief get the live layer for
  now; the design must not block adding more later.

## Anti-goals (would make this a failure even if it works)

- A live number that silently disagrees with the analysis text without saying
  the text is older. The freshness stamp is mandatory.
- A delayed or stale quote shown as live. Every tick carries its source and
  whether it is real-time; a quote older than its poll window greys out.
- Starting an E*Trade login prompt from the background server. Quotes are
  best-effort (as `market.quote` already treats them): a lapsed token falls
  back to Yahoo and the page says so.
- A second renderer that drifts from the first. The live pages are the same
  HTML `render.py` / `render_brief.py` build, plus a live layer.
- Polling all night. Outside market hours the server polls rarely or not at all.

## Constraints

- Plain Python standard library for the server (`http.server`,
  `ThreadingHTTPServer`, server-sent events). No new entries in
  `requirements.txt`.
- Quotes come through the existing `second_opinion.market.quote(symbols, hub)`
  path, which already tries the broker hub's direct quotes (E*Trade
  `/v1/market/quote`, batches of `QUOTE_BATCH`) and falls back to Yahoo per
  symbol with `realtime: False`. Index symbols (`^GSPC`, `^VIX`, `^TNX`, `GC=F`,
  `BTC-USD`, …) go to Yahoo.
- Pages are built by `page.render()` with all data in `window.DATA` and drawn
  client-side by each page's script; `page.standalone()` already wraps a
  fragment into a whole document for a browser.
- E*Trade's token expires at midnight Eastern; `etrade.quote()` returns None
  without starting a login when the token is unusable.
- Settings live in `settings.py` `KEYS`; the existing `replies.pages` key
  (publish long answers as pages) stays.

## Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| **A. Live layer on the existing pages** | Reuses both renderers and the shared toolkit; one look across the plugin. Analysis text stays as of the last build, so it needs a freshness stamp. | **Picked by the person.** |
| B. A new dashboard frontend built for live data | Feels most like a finance site, but is a second frontend to maintain beside two renderers, and they would drift. | Rejected. |
| C. Scheduled rebuild every N minutes with page reload | Simplest; no animation; each rebuild takes 10–30 s and many API calls. | Rejected. |

## Decided by the person

- Move the live pages outside claude.ai; a local web app is fine.
- Approach A.
- Held stocks do not move before 09:30 or after 16:00 Eastern. Day change is
  always the regular session against the prior close. Only index futures,
  bitcoin and the dollar tick outside the session.
- The server runs on demand: a skill run starts it; it is not a login item and
  its URL need not survive a restart.
- Numbers tick with animation, like other finance sites.
- A static-only fallback when the person sets the plugin up that way.

## Design

### Setting

Amended 2026-12-15 (after release review): the default is `live`; static is by
request only, and the get-started setup form asks the question (question 9).

New key `pages.mode`: `live` | `static`, originally default `static` (no change for
anyone who has not opted in; get-started offers it). [My call: default static,
so an upgrade changes nothing until chosen.]

- `static`: today's flow, unchanged. Render, publish to claude.ai (or
  `local_page.py` without an Artifact tool).
- `live`: render as today, then hand the page to the local app instead of
  publishing. The skill replies with the local URL. [My call: live mode does
  not also publish to claude.ai, since the person has no interest in the
  claude.ai copy. Adding "both" later is one more value.]

### Local app: `skills/get-started/scripts/live_server.py` (or `lib/second_opinion/live/`)

- `live_server.py ensure --page NAME=PATH [...]` starts the server if it is not
  running (detached, pid and port in the plugin data directory) or registers the
  new page with the running one, then opens the browser. Prints
  `{"url", "pid", "port", "pages"}`. Exit codes follow the plugin's convention.
- `live_server.py stop` and `status`.
- Binds 127.0.0.1 on a fixed default port with fallback to a free one. A random
  token generated at start is part of every URL path and required on every
  request, so other local web pages cannot read portfolio data from it
  (protects against DNS rebinding and cross-site reads). [My call.]
- Routes:
  - `GET /<token>/` index listing the pages.
  - `GET /<token>/market` and `/<token>/brief`: the last rendered page
    (`page.standalone(fragment)`) plus the live script.
  - `GET /<token>/stream?page=market`: server-sent events. Each event is
    `{"t": iso_time, "market_open": bool, "quotes": {SYM: {price,
    previous_close, change_pct, source, realtime, as_of}}, "derived": {...}}`
    (see "Recompute on the server").
- One poller thread per running server, shared by all open pages: it polls the
  union of symbols the open pages need. Cadence: every 15 s while the US market
  is open (09:30–16:00 Eastern, NYSE holidays skipped). Outside the session
  held stocks and cash indices are not polled (decided by the person); Market
  Flows tiles that trade then (bitcoin, the dollar, gold and oil spot proxies,
  VIX futures where Yahoo has them) poll every 60 s until the 20:00 stop.
  E*Trade's regular-session fields (`lastTrade`, `previousClose`,
  `changeClosePercentage`, as `map_quotes` reads today) are the only ones used.
  [Cadence values are my call; kept as constants in one place.]
- The Yahoo side batches symbols in one download per poll rather than one
  `Ticker.info` per symbol (`market.quote` does per-symbol `.info` today, which
  is too slow for 40+ symbols every 15 s). A batched fast path is added beside
  `market.quote`, keeping its output shape.
- Lifetime (on demand, decided by the person): the server exits after 30
  minutes with no connected page outside market hours, and in any case at
  20:00 Eastern even with tabs open, so a tab left overnight never ticks
  yesterday's analysis. The token is random per start and nothing is saved
  for a restart. [The 20:00 cut-off is my call.]
- A page whose build is from an earlier trading session than today's is served
  frozen with a banner "Built <date>. Run the brief (or market analysis) to
  go live again." and gets no ticks. [My call.]
- After the server stops, an open tab's EventSource fails; the status bar
  shows "Server stopped. Run the brief to restart." and stops retrying after
  three attempts. [My call.]
- The E*Trade hub is built once at start with the existing router's
  best-effort quote hub and re-tried on each poll, so a morning login made in a
  Claude session is picked up without restarting the server.

### Recompute on the server, not in the page

[My call, from the builder check.] The Brief's totals come from
`portfolio-analysis/scripts/summary.py`, whose logic includes money-market
funds counted in positions and cash, 401(k) trusts priced through a proxy ETF
(`snapshot._proxy_market_data`), `day_change_coverage`, per-account day change,
weights and unrealized P&L. Porting that to JS would be the drifting second
renderer this design rules out, and `render_brief.py` promises the page never
recomputes totals. So on each poll the server applies the new quotes to the
last snapshot's positions and reruns the same summary code, then streams the
derived blocks the page draws from. Everything built from prices moves
together: position value, weights, gain vs cost, account totals and bars, the
allocation donut, the Sectors card, movers and their order, and the Headlines
totals line. The page replaces those `window.DATA` blocks and redraws the
affected cards; it does no finance arithmetic. Market Flows works the same
way: the server rebuilds the tile rows (last, day change, week change against
the stored prior week close) and streams them.

### Live layer in the page

A small shared script in `page.py` (`LIVE_JS`), included only when the page is
served by the live app (the static artifact HTML never carries it):

- Each renderer marks its live cells with `data-live="SYM"` and
  `data-field=...` so the script knows which numbers to animate when a
  redrawn card's value differs from the one before. The SSE event carries
  `quotes` plus a `derived` block holding the replaced `window.DATA` parts.
- Animation: number tweens to the new value over ~400 ms and the cell flashes
  green or red for ~800 ms; off under `prefers-reduced-motion`.
- Status bar at the top: "Live · E*Trade real-time + Yahoo" / "Delayed · Yahoo"
  / "Market closed · last tick 4:00 PM" / "Disconnected, retrying". A quote with
  `realtime: False` shows a small "delayed" mark; one older than three poll
  windows greys out.
- Headline card shows "Analysis written 9:40 AM; prices live" when served live.
- Reconnects on its own (EventSource does this) and resumes animation.

### Skill changes

- market-analysis and portfolio-analysis SKILL.md: after render, branch on
  `pages.mode`. Live: run `live_server.py ensure`, reply with the local URL in
  the place of the artifact link. Static: unchanged.
- Rule text that today forbids old holdings presented as current still holds:
  the live Brief's positions (units) are from the last `brief.py` read, and the
  status bar says "holdings as of <read time>". Only prices are live.
- get-started: offer the `pages.mode` choice; `settings.py` gains the key with
  `_choice(("live", "static"))`.

### Tests

- Server: token required; binds localhost only; SSE event shape; poll cadence
  by market clock (injected clock); idle shutdown; page registration.
- Quotes: batched Yahoo path matches `market.quote` output shape; E*Trade
  unusable token falls back without a login prompt.
- Pages: live script absent from static renders; `data-live` markers present
  for every index tile and every position row; the server's Brief recompute gives the same
  totals as `brief.py` when fed the snapshot's own prices.

## Left to the builder

- Module layout (script in get-started vs a `lib/second_opinion/live/`
  package), port number, exact cadence constants.
- How the NYSE holiday list is sourced (a static list for 2026–2027 is fine).
- Tween implementation details and which secondary cells (sector table day
  change, rates tiles in basis points) get live markers beyond the required
  ones.

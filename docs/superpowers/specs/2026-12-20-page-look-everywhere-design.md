# Edges, chat and live prices on every page

Date: 2026-12-20. Status: approved in conversation ("continue until completed").

## Intent

The market and brief pages gained three things in 1.25-1.26: coloured card edges, live prices and a
chat bar that asks Claude about the page. Every other page the plugin builds (about 20 renderers) is
still a fixed claude.ai artifact with none of them. The person wants the same look everywhere. They
expect to use chat more often than live prices, and they rarely open pages on a phone, so serving
every page from the local app on this Mac is acceptable.

## Goals

- **Chat on every page.** Every rendered page opens from the local live app and carries the "Ask
  Claude about this page" bar. A page falls back to a claude.ai artifact only when the app fails
  to start or `pages.mode` is `static` (the person's own choice).
- **Edges with fixed meanings on every page, live or static:**
  - blue: Claude's written reading (the headline analysis card and any card the renderer marks as
    a write-up; a data card that carries a "Today" line keeps its own edge);
  - amber: headlines and news;
  - green: moves with live prices (live pages, during the session);
  - grey: fixed as of the run (live pages, during the session, beside green ones).
- **Live prices where a moving price changes the reading:** valuation, deep valuation, deep pick,
  screener candidates, trading, options and portfolio plan.

## Non-goals

- No live prices on retirement, spending, debts, real estate, taxes, trade review, fundamentals,
  risk, dividends or fixed income: their readings rest on history or figures that don't move
  intraday.
- No change to what any page computes at build time, and no new analysis text.
- No change to how the market and brief pages tick.

## Anti-goals

- An edge colour that carries a judgement (good, bad, risk). Edges say what kind of card it is,
  never whether the reading is favourable.
- A live figure on a page that a reader could take for a re-run of the analysis. Live cells
  recompute only arithmetic on a price (gap to fair value, implied return at today's price,
  distance to a level, position value); the written analysis keeps its build-time figures, and
  the existing "Analysis written TIME" stamp says so.
- A page that fails to show because the live app had a problem. Every failure falls back to the
  artifact flow, as today.

## Constraints

- The page toolkit (`lib/second_opinion/page.py`) is shared by every renderer; changes there reach
  all pages at once and must keep each page working as a static artifact.
- The live server (`lib/second_opinion/live/server.py`) accepts only `market` and `brief` pages,
  each needing a kind-specific input to tick. Chat lives on the same server.
- Skill instruction files have a 500-line limit and a 400-character prose-line limit (tests).
- CI runs on Linux and macOS, Python 3.10-3.13.

## Approaches considered

1. **A generic page kind on the live server, one delivery script for skills (picked).** The server
   gains a `page` kind: any rendered page, with an optional data file for chat context and an
   optional list of symbols to tick. Ticks carry raw quotes; each renderer's own `draw()` does the
   arithmetic, as the market page already does. A new `live_server.py show` subcommand reads the
   page mode, tries the app and prints either the URL or `{"static": true, "why"}`, so every skill's
   publish step becomes the same two lines. Trade-off: each live renderer needs a little page JS.
2. **Server-side derive functions per page type**, like `derive.brief_derived`. Keeps page JS thin,
   but puts seven page types' maths in the server and duplicates what the renderers already compute.
   Rejected: more server code, and the server would need each skill's internals.
3. **Chat as a separate small server, artifacts kept for non-live pages.** Rejected: a claude.ai
   artifact cannot call 127.0.0.1 (its content security policy blocks it), so chat cannot work on
   an artifact at all.

## Design (decided)

### Edges (page toolkit)

- Base CSS gains edge classes drawn with the same 3px inset shadow the live layer uses:
  `.edge-analysis` (blue, `--s1`), `.edge-news` (amber, `--warn`). The live layer's `is-live`,
  `is-fixed`, `is-news` stay as they are.
- A card opts in with `data-edge="analysis"` or `data-edge="news"`; the toolkit adds the class on
  bind, on every page, static or live. The headline analysis card (`summary-card`) is analysis by
  default and switches from its 3px border to the shared edge so all edges look alike.
- The live layer's session-time pass skips cards with `data-edge`, so a blue or amber card never
  turns grey or green. `headlines-card` keeps amber.
- Renderers mark their write-up cards `data-edge="analysis"` (deep valuation narrative, deep pick
  thesis, review and plan write-ups) and news lists `data-edge="news"`.

### Generic live pages (server and CLI)

- `Page.kind` gains `"page"`. A `page` page has a fragment, an optional input JSON (given to chat
  as context, as the market input is today) and an optional symbol list. `built_at` is the time
  of registration unless the caller passes one.
- Polling: in the session, a `page` page's symbols join the union polled for market and brief
  pages; outside it, nothing is polled for it (prices as of the close). Its event carries
  `quotes` and `derived: {"quotes": {...}}`. A page with no symbols gets the off-session event
  only, which is enough for chat and the status bar.
- A page built on an earlier day stays chat-able; only its ticking freezes, as today.
- The live layer merges `derived.quotes` into `window.DATA.live_quotes` and redraws. A renderer
  reads `FA.livePrice(sym, fallback)` (new toolkit helper) when it draws a price-dependent cell.
- `live_server.py ensure` accepts any valid page name: `market` and `brief` keep their meaning;
  other names are `page` kind and take `--input NAME=JSON` (optional) and `--live NAME=SYM,SYM`
  (optional).
- New `live_server.py show --page NAME=FRAGMENT [--input NAME=JSON] [--live NAME=SYMS] [--no-open]`:
  reads `pages.mode`; `static` prints `{"static": true, "why": "pages.mode is static"}`; otherwise
  runs `ensure` and prints its result, or `{"static": true, "why": <error>}` when it fails. Exit 0
  in all three cases, 2 for bad arguments.

### Skill instructions

- Every skill's "publish the HTML with the Artifact tool" step becomes: run `show`; if it prints
  `url`, give that URL as the page link and skip the Artifact tool; if it prints `static`, publish
  as before and say why in one line.
- Market and brief keep their current flows (they already work this way through `ensure`).

### Live renderers

| Page | Ticking cells |
|---|---|
| Valuation (`valuation/render.py`) | price; gap to each fair value; implied return at today's price |
| Deep valuation (`valuation/render_deep.py`) | price; gap to the weighted fair value and each scenario |
| Deep pick (`stock-screener/render_pick.py`) | price; gap to fair value |
| Screener candidates (`stock-screener/render.py`) | price column; gap column where the screen gives a fair value |
| Trading (`trading/render.py`) | last price; distance to each support and resistance level |
| Options (`options/render.py`) | underlying price; distance to each strike and breakeven |
| Portfolio plan (`portfolio-plan/render.py`) | each holding's value at today's price; its weight and drift from target |

Each marks the cards that hold those cells `data-live-card`, and each ticking number
`data-live="SYM" data-field=...`, so the existing flash, tween and stale marking apply.

## Left to the builder

- Exact page names per skill (lowercase, `[a-z0-9_-]`, unique per subject, e.g. `valuation-aapl`).
- Which cards in each renderer are write-ups (`data-edge="analysis"`).
- Test layout, following the existing tests for page, server and script.
- Whether a renderer's live arithmetic lives in one small helper per renderer.

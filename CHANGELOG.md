# Changelog

## 1.29.0

- page chat draws charts: line (with shaded bands), horizontal bar, donut and heatmap. Claude sends the
  chart's data in its answer and the page draws it with the functions its own cards use, so nothing in an
  answer runs or becomes HTML. A chart in a past chat is drawn again when you reopen it.
- the question box says what it will ask about: double-click a card or tile and it reads Ask a question
  about “Performance vs. the market”, with the card outlined. Double-clicking a word keeps the word selected
  to copy and gets the card ready without opening the panel. Esc or × drops it.
- fix: double-click did nothing on cards without an id, which most skills' pages have.
- fix: the brief's day change counted the day before's move for mutual funds such as FXAIX until their
  price for the day came out in the evening. An index fund now borrows the day's move from the ETF tracking the
  same index, marked as estimated, as 401(k) funds already did; any other mutual fund shows none until then.

## 1.28.0

- page chat shows it is working: animated dots appear as soon as you send and stay until the answer
  ends, beside "Looking something up…" while Claude reads or searches.
- the chat panel can be moved. Drag its title bar anywhere in the window, or press Detach; the
  question box moves with it, the corner resizes it, and Dock puts it back. Pages remember where it
  was. On a phone width it stays docked.
- Past chats: every chat is now kept, across all builds of a page, and can be read, continued or
  deleted from the panel. A chat about an earlier build says so and continues with that build's
  figures. When Claude no longer has its session, it becomes read-only. A rebuilt page starts a new
  chat. The newest 50 chats of each page are kept in `live/chats/` in the data directory (mode 0600).
- answers render as full Markdown: headings, nested and numbered lists, tables, code, quotes, italics
  and links. Nothing in an answer becomes HTML, images are not loaded, and only http(s) links work.
- fix: two tabs on one page no longer continue each other's conversation.

## 1.27.1

- page chat works in a Claude Code session that runs on an AWS account (Amazon Bedrock, Mantle or
  Claude Platform on AWS). The chat uses the AWS sign-in of the session that built the page, and is
  billed there. Other sessions still need the claude.ai login, and API keys are still refused.
- each page's chat now uses its own session's account, not that of whichever session started the
  live app. The AWS sign-in is held in the app's memory and never written to disk.

## 1.27.0

- every page now opens in the local live app with a chat bar, not only the market and brief
  pages. Each skill runs `live_server.py show` and publishes a static claude.ai page only when the
  app fails to start or `pages.mode` is `static`.
- price-led pages tick during the US session: valuation and deep valuation (price, gap to fair
  value, scenario upside), deep picks and screen candidates, trading (price against the 52-week
  range, moving averages and swing pivots), options (spot against every strike and breakeven) and
  the portfolio plan (holding values, weights and drift). Figures worked out at the build price
  stay as built, and their cards say so.
- card edges: a blue edge marks Claude's written analysis (summary cards, review findings,
  evidence, belief ledgers, pick theses) and an amber edge marks headlines, beside the green live
  and grey fixed edges.
- scripts: `live_server.py show` and `ensure` take `--page NAME=FRAG`, `--input NAME=JSON` and
  `--live NAME=SYM,SYM` for any page. The screener and plan renderers print `live`, the symbols
  their page ticks, and `global_plan.py` prints `positions`.
- `show` slugs page names (`deep-BRK.B` to `deep-brk-b`), lists symbols it cannot tick in
  `not_live` instead of failing, and falls back to static when the app refuses a page. Deep pages
  whose link is saved (picks, reviews, cases, tax plans, decisions) are still published to
  claude.ai, since a live link ends when the app stops.

## 1.26.1

- live pages are now the default delivery at any hour. The market and brief runs fall back to a
  static claude.ai page only when the local app fails to start, or when you chose `pages.mode
  static`. Before, every run from 8 PM to 4 AM Eastern got the static page.
- the live app keeps serving overnight. It polls no prices from 20:00 to 04:00 New York, so pages
  show the last close, and it stops after 30 minutes with no open tab, as it already did outside
  the session by day. Page chat works overnight too.
- scripts: `live_server.py ensure` no longer prints `{"live_off", "until"}`.
- fixes: `live_server.py` talks to its own 127.0.0.1 server without the system proxy, which
  macOS hands to Python and which kept `ensure` from seeing the server start; it reads process
  command lines at full width, so Linux `ps` no longer cuts off the name it checks before
  stopping a stale server. Both broke the live-server tests in CI.

## 1.26.0

- live pages: ask Claude about the page without leaving it. A bar at the bottom of every live page
  reads "Ask Claude about this page", and a double-click on a card or a top tile (its heading, its
  background, a chart) opens the same chat panel about it. A double-click that selects a word or
  number leaves it selected to copy. Answers stream into
  the panel, with Stop and New chat buttons, and a reload keeps the conversation.
- the chat runs on the Claude Code login, not API credits. It continues from a copy of the
  session that built the page, so it knows the analysis behind it. When that session can't be resumed, it answers
  from the page's own data files and says so. Before the first question it checks that `claude`
  is signed in with a claude.ai account and refuses otherwise. It drops any `ANTHROPIC_API_KEY`
  or Bedrock and Vertex settings from the environment.
- the chat is read-only. It can read files, search the web and run the read-only analysis
  scripts, each only in its exact form (`python3 <plugin>/skills/<skill>/scripts/<script>.py`).
  It cannot edit files, use connectors, or run the order, cancel, preview, login, live-server or
  `settings.py set` scripts, or any script that saves data (watchlist, journal, picks, imports,
  profile, connections and the like), even if your own settings allow them. Questions run
  one at a time per page, up to 4,000 characters, and stop after 5 minutes.
- scripts: `live_server.py ensure` now records the Claude Code session, working folder and
  `claude` path with each page, and the live server adds a chat route. The chat is off while the
  live server is off.

## 1.25.0

- live pages, on by default: the market-analysis and portfolio-analysis pages open in a local app
  on this Mac instead of being published to claude.ai. Prices tick during the US session
  (E*Trade real-time, else delayed Yahoo) while the written analysis and holdings stay as of the
  read. The app listens on 127.0.0.1 only, is off from 20:00 to 04:00 New York time (a run then
  gets the static page) and stops after 30 idle minutes outside the session. A page built on an
  earlier day opens frozen with a banner. `settings.py set pages.mode static` turns it off and
  publishes a fixed claude.ai page as before; the get-started setup form asks which one to use.
- scripts: new `live_server.py` (`ensure`, `status`, `stop`) in get-started; `snapshot.py` and
  `brief.py` take `--keep-input PATH`. If `ensure` fails, the skills fall back to the static flow.
- market page: the S&P 500 trend chart draws its price axis on a log scale, so equal heights are
  equal percentage moves across 5, 10 and 20 years. The shared line chart takes `logY`.
- live pages: the cards arrange once on load. Headlines come first, then live cards, then fixed
  ones during the session, and one group outside it. Inside a group, cards whose data is two or
  more trading sessions older than the page's prices sort below current ones, oldest last. The
  analysis's `order` ranks the rest. Live cards carry a green Live chip and edge, and the
  walkthrough highlights each part of the page in turn.
- headline analysis: optional `cards` adds a "Today" line under each card it names.
- market page: the positioning card adds a plain-language reading grounded in the research notes.
- fixes: the market page ignores E*Trade's rolled previous close after the session;
  statement-import skips buys, sells, dividends and splits with no symbol.

## 1.24.1

- brief page: the Sector exposure card is now Sectors. Each sector's look-through exposure is one
  bar split into stocks you own and what your funds hold. Beside it are the day's move and the gain
  vs cost of the stocks held directly in that sector, with funds and other holdings as one row of
  their own. Hovering a row lists the holdings. `summary.py` adds
  `sector_exposure.sectors[].performance` and `sector_exposure.funds_and_other_performance`.

## 1.24.0

- watchlist: a deep pick now gets two alerts, each with a plain-language label: "Dropped 10% since
  purchase" (`from_added -0.10`) and "Price reached central value" (`price_above` at the central
  value). Saving the pick again moves both; `remove` takes both off; `sync-watchlist` restores both.
  A rule of the same type the person wrote is left alone and reported in `watchlist_kept`.
- watchlist: `summary_text` and alert output show a rule's label (or a plain title such as "Price at
  or above 152.47") instead of the store's field name, and `upsert_rule` accepts a `label`.

## 1.23.0

- refresh: `pick_refresh.py` reports what a rerun of a saved run owes — which finalists need
  research (a new 10-K, 10-Q or 8-K results item, a contradicted belief), which need only a re-price
  because the price moved, and which are current — and with `--repricing` re-runs the valuation
  engine (`deep_run.py --label refresh`) with no research agent. Nothing is scheduled.
- valuation: `deep_resume.py` says which research roles a rerun has to redo, from each role's
  findings file and the ledger beliefs a later dated entry contradicted.

## 1.22.0

- deep picker: the scanners' saved prospect tests join the pool and ride with each candidate into
  its card and its selection record, so a score sits beside the figures behind it.
- deep picker: `pick_select.py` records a preflight (the quick value's bear, central and bull cases
  as annual returns at today's price) and prints one `comparison` table over every shortlisted
  candidate. It is a ranking aid, never a gate.
- evaluation: `pick_compare.py` compares the coordinator's ranking with a deterministic price-first
  baseline and an evidence-assisted selector on the same stored candidates, and names no winner.

## 1.21.0

- deep picker: the run's screens share one market snapshot (`screen/prices.json`), so a name in
  several price pools is asked of Yahoo once, and a snapshot from an earlier run is not used.
- deep picker: a finalist's deep pack starts from its quick reader's card — the card pack's complete
  `edgar.json`, `earnings.json`, releases and `sentiment.json` are reused (marked `seeded`) and the
  scored card and notes land in the baseline as dated evidence.
- research: an accession-addressed filing or exhibit body is kept in a research store and fetched
  once ever, with a manifest of hash, source date, freshness class and missing parts; a body that no
  longer matches its hash is a miss.
- deep picker: one canonical, dated industry artifact per run (`industries/canonical-<industry>.json`),
  merged rather than restated, so a finalist's Industry role adds only company news, positioning and
  contradictions.
- research: the role briefs ask for zero searches by default. A search is for an unresolved external
  belief that can change the model or the value, and records the belief, why the local evidence was
  short, the query and whether it changed anything. The caps stay as ceilings.

## 1.20.0

- lookback: the past screen is point in time. Every EDGAR figure is the latest accession filed on or
  before the screen date, so a later filing or restatement cannot change what it reports, and each
  company is priced from that day's close and the share count, debt and cash on file by then instead
  of today's market value scaled backwards.
- lookback: `--from-year`/`--to-year` runs up to six screen dates and pools them, with a bootstrap
  interval over the periods (median return, beat share, rank correlation) and a coverage block.
- evaluation: the rank correlation is tie-aware and undefined (not perfect) when every return is the
  same, and a constant sample no longer scores 1.0.
- evaluation: `pick_replay.py` compares two run folders on searches by role, missing roles, dated
  evidence, finalists, verdicts and valuations per pass, plus the agreement between them. An
  engineering comparison, not a return backtest.
- evaluation: `pick_outcomes.py` keeps a forward record of every finalist, failures included, and a
  predetermined control sample in `outcomes.json`, and reports the realized return against the
  central, worst and best cases at one, three and five years.

## 1.19.0

- deep picker: `pick_select.py` writes `selection.json` between the quick reads and the deep
  valuations — every candidate's card version, hint and score with the delta, adjusted return,
  evidence, eligibility and a price-first mechanical rank, the coordinator's finalist order, and
  why each name was or was not chosen, plus checks for industry diversity, theme concentration, a
  contrarian and a less-watched growth finalist. A price score raised above its hint needs a dated
  reason, an adjusted return and the delta.
- deep picks page: candidates appear in the order the selection recorded, a finalist's place shown
  as #N with the reason it was chosen; the page no longer ranks them by a sum of the scores.
- deep picker: a `reference` or `stress` scenario label counts only when the model carries its
  evidence — a reference is worth the price within 1%, the stress test names at least two distinct
  `risk_ids` — and an unsupported label is ignored and named, so it cannot change a verdict.
  `--label-policy legacy` keeps the old reading.
- valuation model: `central` names the central scenario (default the first) and is echoed;
  scenario `risk_ids` name the risks a story puts in play, at most one unless the scenario is the
  compound stress test.
- deep picker: `pick_assemble.py` refuses a run the selection record does not support (a finalist
  it did not include, an order it does not give, a card changed since), re-runs every valuation
  from its saved `model.json` (the value within a cent, the return within a millionth, one input
  digest across the model, the outputs and the run history), and requires a red team run of that
  model with no unresolved `NO_BEST_CASE`.

## 1.18.6

- market page: Indices, rates and macro moves up to sit right after the headline analysis, as a grid of small tiles (last value, then the day · week move) in place of the table, two rows on a desktop.
- market page: the S&P 500 trend chart and the interest rates chart share a row, Sectors sits beside Fund flows, and the money-fund line beside Short volume; when one card of a pair is hidden, the other takes the whole row. Charts draw at their card's width and redraw when it changes.
- market page: Positioning moves below Sectors and Fund flows.
- market page: the S&P 500 trend chart and the interest rates chart open on the last year.
- market page: the sectors table keeps the 20-reading ETF flow and leaves the 5-reading one to the Fund flows bars beside it; the trend table uses short headers, and its note explains them.
- shared page toolkit: the pair rule (`.grid2.pair`) moves from the brief page into the shared stylesheet.
- README: the Market Flows screenshot shows the new layout.

## 1.18.5

- brief page: Performance vs. the market sits beside Headlines in the first screen, and Accounts beside Upcoming events, so no card leaves half a row empty; when one card of a pair is hidden, the other takes the whole row. Headlines shows seven rows beside the chart.
- brief page: the performance chart opens on the last month (1M), or All when the history is shorter, and draws at its card's width so its labels stay full size; under 520px wide the date axis names the day for a range under four months (Nov 18) and the month and year for a longer one (Feb '26).
- brief page: Upcoming events wraps only its Event column, so dates stay on one line.
- shared page toolkit: the line chart takes an optional `width`; every other page draws as before.
- skill style guide and portfolio-analysis: space on a page is scarce, the first screen most of all.

## 1.18.4

- brief page: Accounts draw each account's day change as a green or red bar from one zero line, with the dollar and percent change beside it and the value and share under the name; an account whose move is partly estimated from a public fund is marked "est.", one with no quotes shows "—", and an empty account is left out with a note.
- brief page: Movers rank by dollar change, so the holding that moved the total most is always listed; a 401(k) fund priced from a public fund joins them, marked "est.", with no stories fetched for it.
- brief page: what moved comes first. Movers and Upcoming events sit under Headlines and Accounts; Allocation, Sectors, Holdings and the performance card follow.
- brief and market pages: "What this means for you" speaks plainly and picks only what matters most: one to three short points of 45 words at most, led by what happened to your money in dollars. The card rejects finance jargon there (basis points, percentile, positioning and the like), which stays in "What stands out".

## 1.18.3

- brief page: Headlines and Accounts share a row, so the short Accounts card no longer leaves a column of empty space; with no headlines, Accounts runs full width.
- brief page: Allocation sits beside Sector exposure, and Movers today runs full width.
- brief page: Performance vs. the market moves below Holdings, so the day's cards come first.
- README: the portfolio brief screenshot shows the new layout.

## 1.18.2

- market flows page: the stat tiles sit at the top, above the headline analysis, as on the brief.
- market flows page: the headline analysis can carry one chart beside its text (`chart` in the summary file): `index_moves` (the week in the S&P 500, Nasdaq, Dow and Russell 2000), `sector_moves` (each sector fund's week), `crowding` (each trader class's S&P 500 futures percentile with the crowded ends shaded), `trend_gaps` (the 200-, 100- and 50-week gaps with each neutral zone and median) or `yield_moves` (the week in Treasury yields, in basis points). A chart whose data is missing is left off.
- summary card chart: each market chart adds a line reading its figures (for `crowding`, which classes sit in a crowded zone), and the summary file takes an optional `chart_note`, up to 25 words, saying why the chart fits the headline. On `crowding` a crowded class's dot turns amber and its value reads "crowded"; the shaded ends are the crowded zones drawn on every row.
- market flows page: the S&P futures tile label carries one tooltip explaining the three percentiles, in place of a tooltip on "percentile" alone.
- market flows page: the line under the title gives only the date each source runs to; the figures it repeated from the tiles move to the note shown when JavaScript is off. The crowding chart's note is one sentence.
- charts on every page: a line chart's tooltip names the nearest point's full date (Sep 4, 2026) in place of the axis label, and flips to the cursor's left near the right edge so it stays on screen.
- charts on every page: a date axis spanning two years or more labels each year on its January 1 (2022, 2023); a shorter one names the month with the full year (Sep 2026), never a two-digit year that reads as a day.
- README: a Market Flows sample page, rendered from invented fixtures (`docs/samples/gen_market.py`).
- deep review pages (portfolio, property, tax plans, decisions) and the deep valuation page: the stat tiles sit above the headline and the findings, so every page opens with its figures.
- summary card: the chart layout and drawing helpers are shared by the brief and market pages.

## 1.18.1

- daily brief: Movers today is one list from the largest gain to the largest loss, so the losers no longer run in reverse.
- daily brief: a fund (ETF or mutual fund) with no announced ex-dividend date gets an expected one, a year after last year's date, labelled as expected in Upcoming events. A fund whose last ex-date is over 400 days old gets none.
- brief page: the total tiles sit at the top, above the headline analysis, and the analysis can carry one chart beside its text (`chart` in the summary file: `day_split`, `top_movers`, `vs_market` or `mix`), picked per day.
- daily brief: movers' news keeps only stories about the company: no tickers, the company's ticker first, or its ticker in the title.
- headlines: one severity rule across sources. Alerts are a fired watchlist rule or journal stop, a dividend cut, a band breach, a payment due within 3 days, a wash sale from the last 30 days that disallows $10 or more, an index move of 2% or more, or a VIX at or above its 95th percentile. Earnings within 7 days, new filings and other market readings are notices. Ex-dividend dates, fundamentals flags and smaller or older wash sales are info, so they no longer crowd out market news.
- tax headlines: lots of one symbol sold the same day are one wash sale, with the disallowed amounts summed.
- brief page: Holdings shows the top ten and Upcoming events the next eight, each with a View all button. A search or account filter shows every match.
- README: the portfolio brief screenshot shows the new layout.

## 1.18.0

- debts, daily brief: payments are never reported past due. Statements are entered by hand and often weeks old, so the latest statement's due date is carried forward a month at a time to the next date on or after today (`next_due_date`, with `due_projected` when it was carried). The `PAST_DUE` flag, the brief's past-due and stale-statement headlines and the debts page's red past-due rows are gone. Each loan or card's next payment now appears in the brief's Upcoming events table, and a payment due within 7 days is still an alert.
- portfolio summary: "What stands out" explains the day from the positions that moved and their dollar amounts, not from the cash share, which is the same every day.
- deep reviews: the portfolio, property, trade and tax-plan deep reviews run only when asked for by name. The depth setting now governs valuations and picks alone, no reply offers a review, and a re-check reports what changed without proposing a new run.
- picks, watchlist: the watchlist follows the picks. Saving a deep pick puts it on the watchlist with an alert at the valuation's worst-case value (the lowest scenario value, leaving out stress tests and reference scenarios), saving it again moves the alert, and removing the pick takes it off. A price alert the person or the trade journal set is left alone. `picks.py sync-watchlist` sets the alert for every saved deep pick.
- portfolio summary, market flows: "What this means for you" goes deep. It is now up to five labelled points, one per asset class the person owns, each tracing a market reading (rates, yields, trend, sector moves, flows, positioning) to the holding it acts on, with the arithmetic shown and both sides named. The portfolio summary runs `indices.py` first so it has the rates and sector moves to read against. A plain-string `for_you` still renders as one paragraph.
- deep valuation: the share price chart in the About card has a title naming the symbol, the interval and the span.
- market flows: an "Interest rates" card right after the S&P 500 weekly-averages chart: the fed funds rate, the 2- and 10-year Treasury yields and the 30-year mortgage rate from FRED, with range buttons from a week to 20 years and each rate's level and change in points. `indices.py --history` adds them as `interest_rates`; a series FRED can't serve is listed under the chart and left off. (The chart briefly sat under the portfolio summary's performance chart; it has moved here.)
- pages: line-chart end labels that would overlap are pushed apart, so close finishes ("Dow" and "All accounts") stay readable.

## 1.17.1

- portfolio summary: the performance chart fetches history by default. An account with no ledger rows gets the last two years of broker activity (E*Trade direct or SnapTrade) on the first summary, so no separate statement import is needed; accounts with rows still get the one-week overlap. `LEDGER_EMPTY` now means the brokers returned nothing, and points to CSV imports for older history.

- portfolio summary: range buttons that reach before the line's first day are visibly disabled (faded, dashed, not-allowed cursor) with a "History starts …" tooltip.
- portfolio-analysis: `history.py` reads more ledger shapes instead of breaking on them. A 401(k) `exchangeIn`/`exchangeOut` row is a fund-to-fund swap (units move, cash nets out), and `realizedGainLoss` is ignored. A DIVIDEND row with units whose description says "reinvest" (E*Trade) is the BUY it is. A money-market fund no longer held is cash when its ledger text says "money market" (FTEXX, SPRXX). A fund no longer held with no public price is valued from its proxy, anchored on its last trade price; `history_report.py` finds the proxy from the ledger text. When both split readings fit, the pre-split trade prices against Yahoo's adjusted close decide, and with no close before the split there is nothing to decide.
- proxies: large-cap value fund names ("SSGA LG CAP VALUE") map to VTV.

## 1.17.0

- portfolio summary: the page has a "Performance vs. the market" card after the headline analysis. It draws the portfolio's time-weighted return against SPY, QQQ and DIA, with range buttons (1M, 3M, YTD, 1Y, All) that rebase every line to 0% at the last close on or before the start of the range (so YTD counts the year's first day), and a line per account. The history flags join the page's flags.
- portfolio-analysis: new `history_report.py` rebuilds each account's daily value from the ledger and today's positions, chains a time-weighted return per account and combined, and fetches the benchmarks in one Yahoo download. Funds with no public price are valued from a proxy ETF and the account is marked estimated. Each account's line starts at its own oldest ledger row. An unpriced holding is valued with its contract multiplier (taken from its trades; an option with none is a break), and unpriced holdings together must stay under 1% of the account. A trade with no symbol is a break. It tops up the ledger with broker activity from a week before each account's last row and saves `ledger.json` when any was added; a broker whose activity can't be fetched has its accounts excluded with `BROKER_UNAVAILABLE`, and with `--partial` the SnapTrade twin of a logged-out E*Trade account is left out rather than drawn. Each series carries a precomputed 1Y (or All) `headline` against SPY. An empty ledger exits 0 with `LEDGER_EMPTY`. The pure math is in the new `history.py`.
- portfolio-analysis: `render_brief.py` takes `--history`. A page built without it renders as before. The summary flow runs `history_report.py` after `brief.py` and renders without the card, with a one-line reason, if it fails; the check-in and `--no-headlines` briefs do not run it. The reply gains a one-line portfolio-vs-SPY figure read from the combined series' `headline`.

## 1.16.0

- market analysis: the trend chart has range buttons. "5 years" is the weekly chart as before, and "10 years" and "20 years" extend it; "1 week", "1 month", "3 months" and "1 year" switch to daily closes. Each day carries the 50-, 100- and 200-week averages with that day's close counted as its week's close, so the last daily point equals the headline reading. The three shorter ranges scale the axis to the close and name any average that falls off the scale.
- market analysis: every name in the indices, rates and macro table opens a modal with its daily closes over the trailing year, the same range buttons, and the high, low and change over the period. Yield changes are in basis points.
- market analysis: every sector in the sectors table opens a modal with its fund's ten largest holdings, each one's share of the fund, and the fund's price chart. The holdings come from Yahoo, which gives them no date.
- market analysis: `indices.py` takes `--history` (daily closes per row, `trend.daily`, and a `trend.series` of twenty years of weeks in place of five) and `--holdings` (`top_holdings` per sector row, one Yahoo lookup per fund). Both are off by default, and the flows steps turn both on. A page built from a result without them renders as before, with no buttons.
- market analysis: the ETF flows card is now "Fund flows" and reads in plain words. Bars run right of a centre line for money in and left for money out, in order of share of the fund, with the share and the dollars in their own columns. The card and each tooltip give the dates the window covers in place of "5 obs" and "20 obs". `flows.py` carries those dates: each flow has `flow_*_from` and `flow_*_span_days`.
- market analysis: the daily charts label and hover on dates that have a close, formatted in UTC, so a close is never labelled a day early or on a weekend.

## 1.15.0

- get-started: the first run asks every open question in one form instead of one message at a time. In Claude Code the form uses the question tool, one tab per question; elsewhere it is one numbered message answered in one reply. A question whose answer is already saved is not asked.
- get-started: each question is a direct choice among what the plugin offers, and each choice says what the plugin does with it. The form asks about depth (Standard or Deep, with the time and usage each costs), which the first run used to pass over. It no longer asks the pre-trade check question.
- get-started: the employer stock question names what it means (stock awards, a purchase plan, shares held) and offers three choices with their effect: sold on arrival, kept, or none. It saves the policy with the ticker.
- get-started: the first run ends with a guide: the setup items, questions to try, a table of common requests with their slash commands, and three closing lines.
- installer: going back to the brokerage picker discards what was typed for a connection no longer chosen. Entering a SnapTrade key, going back and choosing E*Trade alone no longer saves both. A key saved before the run is still kept.
- report pages: a session with no Artifact tool (a model from another provider, a headless host) now gets the page as an HTML file before falling back to markdown. The new `local_page.py` in get-started wraps the rendered page into a whole document, saves it under `pages/` in the data directory and opens it in the browser. Every page-producing skill carries the rule.
- portfolio deep review: the page opens with "What this review did" and "What it found" (headline, summary, two to five required `conclusions`, and the same result in numbers), then the evidence in numbered sections that each say what they hold and why. Each bet has a plain-language reading and the verdict labels are defined. A "How to read this page" walkthrough steps through the sections.
- every skill: the shared **Writing** block grows from five rules to ten, and every subagent role file carries them. The new rules: lead with the answer; put a figure, date or source where a vague word would go; state a doubt once and give each side the weight its evidence has; cut sentences the reader would not miss; say what is, in plain words. `docs/skill-style.md` lists the fault each rule answers and the order a free-form reply or page follows.
- portfolio-analysis: the free-form analysis reply has an order: the answer, the evidence, the reasoning, what it means for stated goals, and the limits.
- portfolio deep review: the reply follows the same account (what it did, what it found, the largest bet, the other bets, how to read the page), and the start message says a run can take up to an hour.

## 1.14.0

- deep valuation: the page opens with an About card. It carries the company's profile facts from `baseline/fundamentals.json`, a business summary written by the valuation's research, and a five-year weekly share-price chart. `render_deep.py --case` fetches the history from Yahoo and writes both into `page.json`, so a later `--in` run reproduces the page without a fetch. A failed fetch publishes the page without the chart and adds `PRICE_HISTORY_UNAVAILABLE`. Without a written summary the card shows Yahoo's description, clipped at 90 words. `blocks.json` gains an optional top-level `company` object; an input without it renders as before.

## 1.13.0

- every skill: a shared **Writing** block closes each `## Rules`, and every subagent role file carries the same rules. Spell out each acronym and shorthand at first use, with labels (scenario names, headlines, column headers) counting as a first use. Cut adjectives and adverbs that carry no fact. Use the active voice. Keep sentences under about 25 words. Give each list a heading or lead-in, or write it as prose or a table with headers. A deep valuation had named its central scenario "slower comps" without saying comps meant comparable-store sales. `tests/test_skills_structure.py` pins the rules verbatim.

## 1.12.0

- stock screener: every priced survivor carries `ma200w_gap` (the latest weekly close against its 200-week simple moving average, less 1) and `ma200w_slope` (that average against its value 52 weeks earlier, less 1), built from the same batched Yahoo download as momentum, now about five years of daily closes grouped into weeks. Two price criteria use them, `max_ma200w_gap` and `min_ma200w_slope`; no preset sets either, and a missing figure fails. The screen page shows "vs 200-wk avg" beside the value ranking and "200-wk slope" beside the growth ranking.
- look-back: past screens get the same figures as of the screen date, and `summary.by_ma200w` splits the survivors' median forward return by below or above the line and by rising or falling slope. Look-backs from 2022-07, 2023-07 and 2024-07 found no consistent edge: value survivors below the line lagged twice and led once, and nearly every growth survivor had a rising slope. So the figures are reported as context and not filtered on.
- deep picker: `prospects.py` rows and each card's data file carry a `trend` block with the same figures (cards from one batched download for the whole pool; `TREND_UNAVAILABLE` when it fails). Quick readers treat it as background, not a score.
- deep picker growth runs start with a theme scout: one subagent with 6 searches that reads current dated news and data for three to five themes that may drive fast growth, marks each `crowded`, `mixed` or `overlooked` from valuation against its history, flows and coverage (at least one not crowded), and names up to five prospects per theme that pass the growth prospect tests. It writes `context/themes.json` and `themes.md`. The industry scanners read the themes as hypotheses to test. `pool.py` adds the theme prospects beside the scan and the screens (`origin` `theme`, `themes` on every row, each theme its own group in the trim), so the scout adds candidates and never narrows the pool. The picks page gains a Themes card and a "Themes scouted" funnel stage, candidates name their theme, and at most one finalist may come from a crowded theme. Growth runs budget on `picker-growth-N` (the picker plan plus `scout` 6: 133, 156, 159).
- stock screener: the picker-flags table moved from SKILL.md to `references/picker-flags.md`.

## 1.11.0

- market analysis: `indices.py` carries a `trend` block, the S&P 500's last weekly close against its 50-, 100- and 200-week simple moving averages, built from daily closes grouped into weeks so the week in progress counts at today's close. Each gap is ranked against every week since 1950 and given a level: `extended` at or above its 80th percentile, `depressed` at or below its 20th, `neutral` between. It reports the gap, the average, the percentile, the median gap and how often the index has closed below that average. The levels are cut on the gap's own history because the index drifts up and the typical gap is positive (median about +17% for the 200-week, +5% for the 50-week). The note says plainly that this is distance from trend and not a valuation. Since 1950 no window has said much about the next five years; over the next year an extended 50-week gap reads as momentum and an extended 100- or 200-week gap was followed by more down years. The trend needs one extra daily download. A failure turns `trend` to null and leaves the rest of the snapshot intact.
- market analysis: the page has a trend card between the tiles and the indices table: a line chart of the S&P 500's weekly close over five years led by its 200-week average and a shaded neutral zone (the 20th to 80th percentile gap, from `band_low_pct` and `band_high_pct`), with the 100-week dashed and the 50-week dotted as a momentum line, and a table of each gap's level, percentile and typical gap. `trend.series` carries the chart's data. The static headline line names the 200-week gap, and summary links can point at `trend-card`. The tiles drop from nine to five: the S&P 500 tile carries the 200-week level, the three S&P futures tiles become one tile of percentiles, and the sector ETF flow and money-fund tiles go (their cards remain). The indices table is grouped by kind with units on each value, and Treasury yield moves are shown in basis points rather than as a percent of the yield. The crowdedness heatmap's class headers carry the same tooltips as the contract tables, and Other reportables gains a definition. `page.py`'s line chart takes per-series `width`, `dash`, `opacity` and `endLabel`, and per-band `opacity` and `legend`. The market overview steps quote all three levels among the headline numbers.

## 1.10.0

- deep picker gate: a scenario marked `"reference": true` is shown for comparison only and never gated. The valuation steps write the scenario the price implies with that mark when no supported story reaches the price. Before, the growth gate could take that scenario as the best case and judge the price against itself. `model.py` validates the mark, `deep_run.py` leaves it out of `position` and `NO_BEST_CASE`, re-checks leave it out of the price levels, and the deep page labels it "Reference only".
- deep picker: growth quick reads start from a `yardstick` in each data file, a reverse DCF at today's cash margin. It gives the revenue growth the price already assumes and the growth a 2x in five years needs, measured against the analysts' next-year growth. `upside_hint` comes from it. The old hint used the quick DCF, which caps growth at 15%, so nearly every fast grower scored 1 or 2 and every quick reader overrode it by hand. A free-cash-flow margin more than 15 points above the operating margin is left out (`CASH_OUTRUNS_PROFIT`: customer float or loan funding), and financials get no yardstick.
- deep picker: the finalists are ranked on the price score first. A growth run reads each yardstick before choosing and includes a less-watched name (15 analysts or fewer, or under $20B) when one scores 3 or more on upside. No more than two finalists can ride one theme. The deep valuations run in two waves, so a second-wave finalist that shares the first wave's reason for failing is swapped for the next name. When a growth finalist's best case misses the multiple by 0.25 or less, the reply names the `picker.growth.min_upside` setting.
- deep picker: `pool.py` trims industry by industry, one name from each industry in turn. Before, names found by both a scan and a screen went first, and in the first growth run they filled the pool and cut every industrial prospect.
- deep picker: the balance-sheet check uses trailing-twelve-month operating income (plus the annual D&A) when EDGAR has it (`leverage.ebitda_basis`). A fast grower whose last annual profit was small, like BE, no longer fails on last year's figure. `fundamentals.py`'s `ttm` adds `operating_income`.
- FRED works again: its servers began dropping the plugin's `second-opinion/1.0` User-Agent (seen as a read timeout), so `pick_prep.py` wrote an empty macro snapshot. `fred.py` now sends urllib's own default User-Agent, which FRED serves.
- valuation: the default equity risk premium is Damodaran's implied 4.41% for 2026-11-01 (trailing 12 months with adjusted payout). The 4.2% it replaces was labelled 2026-10-01 but was his start-of-2026 figure.
- valuation: `inputs.py` raises `MARGINS_RISING` beside `CYCLICAL` when the free-cash-flow margin rose every year. A business scaling up looks the same as a cycle's upswing, and the flag's message now names both readings. The maths is unchanged.
- deep valuation and deep picker: research roles never run `budget.py`. They report their searches and the orchestrator records them once. Before, roles sometimes recorded their own counts and the orchestrator counted them again.

## 1.9.0

- deep picker: a growth mode. Ask for growth stocks, or companies that could double, and the picker runs `--profile growth`; otherwise it runs the value mode as before. Growth runs screen on the `growth` preset without its cash and dilution tests, test each industry's prospects on revenue trajectory (6 of 8 quarters up and 15% over the year), funding, reinvestment and scale, and health-check the pool with `health_growth`, which fails a burning company only when its cash covers under two years of the burn.
- deep picker: growth quick reads score `quality`, `direction`, `tailwind` and `upside` in place of `value`. `cards.py` gives each data file an `upside_hint` from the quick value's bull and base against the price.
- deep picker gate: a growth finalist passes when its best case reaches `picker.growth.min_upside` (default 2.0, double) times today's price over the horizon and the central scenario is worth more than the price. The worst case is shown and not gated, so a growth pick can lose money in its bear case. `pick_assemble.py --min-upside` sets the multiple for one run, and the page is titled Deep Growth Picks.
- valuation: every deep valuation carries a best case, a scenario better than the central one with its `must_be_true` points tied to dated ledger claims. `deep_run.py` raises `NO_BEST_CASE` when there is none, and the Red team attacks the best case.
- picks: each saved pick has a style, `value` or `growth` (`picks.py save-deep --style`, a pick saved before 1.9.0 is value). A saved pick never changes group on its own: `STYLE_KEPT` says the new valuation was saved under the old style, and `--restyle` moves it. A growth pick's re-check watches the upside price in place of the hurdle price.
- portfolio-plan: the picks sleeve keeps growth picks apart. Money reaches value picks unless you name a group: `--group growth` or `--mix VALUE,GROWTH` (dollars or percentages) on `sleeve_run.py add` and `plan.py contribute --sleeve PICKS`. Nothing sells or trims a growth pick: a rebalance holds them (`GROWTH_HELD`), `GROWTH_OVER_CAP` marks one past the 5% pick cap, and the global plan never sells one. `GROWTH_BY_REQUEST_ONLY`, `NO_GROWTH_PICKS` and `GROWTH_PICKS_OVER` explain why money stayed as cash or the sleeve was left over its target.
- settings: `picker.growth.min_upside`, a number above 1, default 2.0.

## 1.8.0

- portfolio-plan: adding money to the picks fills toward target by default. Each pick's target is its strategy share of the sleeve after the deposit, and the money goes to the picks below target, in proportion to how far below they are; a pick above target gets nothing and nothing is sold. Before, the money was split by the strategy's shares whatever each pick held, so a pick that had drifted low never caught up without a selling rebalance.
- portfolio-plan: `open SYMBOL --amount A` puts the new pick in the same fill at $0 with its own share (its valuation tilt under `valuation`, its market cap under `market_cap`), instead of giving it the median pick value and splitting the rest. Without `--amount` it still opens at the median.
- portfolio-plan: `--split` keeps the old split for one run. Under `size` weighting fill and split are the same. `settings_used.allocation` says which ran.

## 1.7.0

- deep valuation and deep picker: the research is fetched once, before any subagent starts. A research pack per company holds the SEC financials, the filing text, the earnings releases, the analyst consensus, a quick value and the red-flag passages, with an index of the files and the script commands. Subagents read it instead of fetching the same filing many times, so a run makes far fewer tool calls and finishes sooner.
- fewer searches: a deep valuation plans 25 web searches (it was about 30) and a deep picker with three finalists plans 127 (it was 160). Analyst targets, ratings and estimates come from Yahoo through `sentiment.py`'s new `analysts` block, and the company's own results come from its earnings releases, so neither costs a search.
- new search caps: Forensic accountant 1, Management claims 3, Industry and news 6 (4 inside the picker), Segment economics 1, Thread deep-dive 2, Red team 2, Industry scanner 6, Quick reader 1 per company. `budget.py` holds the plans (`valuation`, `valuation-picker`, `picker-3`, `picker-4`, `picker-5`) and keeps the count.
- valuation: one thread round of up to four threads by default. A second round of up to two threads runs only when a scenario's value moved more than 10% in the first, and there is no third. The Red team still runs after the threads.
- valuation: `deep_prep.py` makes the case folder, the pack, the budget and a model skeleton in one call. `deep_run.py` runs the model and the returns and says whether a second round is due. `render_deep.py --case` builds the page from the case folder.
- stock-screener: the deep picker's quick readers all start at once, one per batch of five companies, instead of in waves of three. Each reads a data file and a pack that `cards.py` fetched beforehand.
- stock-screener: `pick_prep.py` writes the macro snapshot from FRED, runs the screens and starts the budget. `prospects.py` runs the industry scanners' four prospect tests on up to 25 tickers in one call. `pool.py` merges, trims and health-checks the candidates. `pick_assemble.py` runs the gate, builds the page and prints the commands that save the picks.
- news headlines work again: the Yahoo feed the plugin read had stopped answering, so `sentiment.py` and the brief's headlines now fall back to Yahoo search.
- valuation: a foreign filer whose statements are in another currency than its share price no longer gets a cash-flow value, in standard or deep depth. `inputs.py` flags it `CURRENCY_MISMATCH`.
- A typical deep valuation now sends 8 to 11 subagents, and a deep picker 25 to 35.
- stock-screener: a balance-sheet check before the deep valuations. `cards.py` gives every data file a `leverage` block: net debt today (the latest quarter) against the latest annual EBITDA, and interest coverage. A name over 2x net debt to EBITDA or under 6x coverage starts its value hint at 3 at most and is not a finalist. `DEBT_CHANGED_SINCE_ANNUAL` marks a company whose debt moved a lot since its last 10-K, whose annual leverage figures are then stale.
- valuation and the deep picker's gate: the worst case judged is the severest single story. A scenario that stacks several risks is marked `"stress": true`; the page labels it "Stress test", and the gate reports its return without failing on it.

## 1.6.0

- trading: every order belongs to trading. The protocol (account choice, dollar amounts, the pre-buy check, the preview, one confirmation block, cash-account settlement) moved there from portfolio-analysis, which hands order requests on.
- portfolio-analysis: the daily brief and "check in" are its first part. portfolio-snapshot's scripts are under `portfolio-analysis/scripts/`, and `render.py` is `render_brief.py`. "How is my portfolio" and "how diversified am I" are one conversation.
- personal-finance: the debt register is part of it. debt-tracker's scripts are under `personal-finance/scripts/`, and `render.py` is `render_debts.py`. Recording statements and planning their payoff are one skill.
- installer: an install that listed `portfolio-snapshot` or `debt-tracker` keeps the merged skill, and `--skills`/`--without` accept the old names. 23 skills, no capability removed.
- headlines: the brief's events and debt headlines carry the new skill names, so one already dismissed shows once more as new.

## 1.5.0

- get-started: one skill replaces `setup` and `onboarding`. "Get started with Second Opinion" runs the first run as seven steps, each skipped when already done: check, keys, connect, accounts, depth, portfolio plan, about you. The flow can stop at any step and pick up there. Settings, extras, repairs and the profile are the same skill.
- get-started: `roles.py` shows every account with a proposed role (trading, retirement or savings) and `--accept` saves the proposals; a saved role is never overwritten.
- get-started: `configure.py keys` takes brokerage keys in a terminal without Node: hidden input, `.env` at mode 0600, other lines kept.
- get-started: the profile asks three questions (approach, horizon, the check before a buy). The other fields stay optional and are no longer asked. The first run records the standing plan answers once: employer stock, the picks' target, a cash reserve and the short-term gains policy.
- renamed commands: `setup/scripts/settings.py`, `setup/scripts/inbox.py` and `onboarding/scripts/profile.py` are under `get-started/scripts/`. An install that listed `setup` or `onboarding` keeps `get-started`, and `--skills`/`--without` accept the old names.
- installer: the guided installer installs every skill and no longer shows a skill picker; `--skills` and `--without` still choose. The README leads with the marketplace install, and the checkout install moved to `docs/install.md`.

## 1.4.0

- hooks: one session inbox replaces the watchlist and picks notices. It has at most six lines under `Second Opinion, N things:`, each ending with the sentence that handles it: cash that arrived, vested employer shares, picks due for a re-check (and how many wait for a 10-Q), new watchlist alerts. Nothing new prints nothing. "Show my watchlist" still gives the full table.
- portfolio-snapshot: the last-read record keeps per-account cash and units, and lists arrivals between full reads: a cash rise of $100 or more in an account that sold nothing, and new units of an employer member. An arrival stays until the cash or shares are spent.
- portfolio-snapshot: "check in" runs one sequence in one reply: the E*Trade login when needed, the brief, the plan status, then what arrived and what is due.
- portfolio-plan: unset decisions no longer stop a run. An unset short-term policy runs as hold; an unset employer uses the vest deposits found in account history as employer stock, or none. A `STANDING_DEFAULT` flag (formerly `DECISION_NEEDED`) names the assumption and the sentence that changes it.
- portfolio-plan: "put the new cash to work" contributes the arrived cash, and "my RSUs vested" follows the employer policy (under `sell_on_arrival`, the sale first, then its proceeds as a contribution). An approved trade list goes straight to the pre-buy check, the previews and one `confirm`.
- trading: a broker's fractional refusal saves `accounts.<id>.whole_shares`, and plans that touch that account then size in whole shares.

## 1.3.0

- portfolio-plan: the rebalancing and core-satellite skills are one skill, `portfolio-plan`, with one plan in which the picks are a sleeve. The global plan rebalances classes, funds and the sleeve as one line; the picks keep their own rules inside it (four weightings, held picks, the 25%/$250 trim band, same-account routing, specific lots).
- portfolio-plan: `plan.py` is the one entry point. `status` shows the sleeve mix, drift against saved targets and the pace of a glide. `contribute AMOUNT` routes cash already deposited: the picks first while they sit below their target, the rest by the targets with no sells, or into the core funds held, pro rata, when no targets are saved. `withdraw AMOUNT`, `rebalance` (no targets: today's weights offered, no trades), `rebalance --sleeve PICKS` and `open SYMBOL` cover the rest.
- portfolio-plan: renamed commands. `rebalancing/scripts/plan.py` is `portfolio-plan/scripts/global_plan.py`. `core-satellite/scripts/run.py add` is `plan.py contribute AMOUNT --sleeve PICKS`, `run.py new-pick` is `plan.py open`, `run.py rebalance` is `plan.py rebalance --sleeve PICKS` and `run.py mix` is `plan.py status`. `run.py deposit` is `plan.py contribute`. `run.py grow`, `plan-step` and the step-up plan become a target with a date (`plan.sleeves.PICKS.glide`). `core-satellite/scripts/settings.py` is gone: settings change through setup's `settings.py set`.
- portfolio-plan: an account's saved role decides taxability (trading and savings taxable, retirement tax-advantaged); accounts with no role keep the raw-type guess.
- settings: schema 2. The picks sleeve has a `target` and a `glide` instead of a ceiling, increases and a step-up plan. A schema-1 file upgrades in place: a ceiling below 1 becomes the target, a step-up plan becomes a glide, and the retired values are kept under `meta.retired`. The employer sleeve holds `members` and a `policy`.
- installer: a previous install that listed `rebalancing` or `core-satellite` keeps `portfolio-plan`, and `--skills`/`--without` accept the old names.
- hooks: the core-satellite step reminder is gone with the step-up plan.

## 1.2.0

- depth: research depth is a saved setting, `depth` (standard or deep; standard by default). Say "change depth" to set it; Claude states what each choice costs first. Standard keeps today's behaviour, with "deep dive" and the other upgrade words still giving one deep answer.
- depth, deep: a valuation or a pick is deep or it is not given. `picks.py save-light` exits 2 (`DEPTH_DEEP`), `check` on a light pick exits 2 (`DEEP_VALUATION_NEEDED`), and `list`, `due` and the session summary mark saved light picks as needing a deep valuation. Nothing saved is changed, and switching back to standard restores them.
- core-satellite: at deep depth, light picks hold (`DEEP_VALUATION_NEEDED`), `--include-light` and `new-pick` on a light pick exit 2, and a saved `include_light` is ignored. `settings_used` reports `depth`.
- hooks: at deep depth each session starts with one depth rule (`hooks/depth-deep.md`) that every skill follows: reuse a current deep result, state the size of a deep run, and ask before starting more than `deep.ask_above` (default 3) deep valuations.
- valuation: the quick page says "Standard depth" under its title, so it can never pass as a deep one.
- setup: "show my settings" lists the six skills that have a deep path.

## 1.1.0

- settings: one `settings.json` in the data directory now holds every setting: depth, accounts and their roles, the portfolio plan (targets, classes, bands, the picks and employer sleeves), taxes, the pre-buy check, reply switches and lessons. On first run it takes in `installed.json`'s extras, `core-satellite.json`, `targets.json` and the profile's account roles; the last two files are renamed to `.migrated`, never deleted. `.env`, `installed.json` and `profile.json` stay where they are.
- setup: say "show my settings" to see each group as a table with defaults marked, "change a setting" to set one (`settings.py set`), or "is there an update" to compare the installed and latest versions. Turning an extra on or off no longer runs the installer and applies from the next session.
- updates: the next session after an update prints "Second Opinion updated to X" once. Update with `claude plugin marketplace update second-opinion` and `claude plugin update second-opinion@second-opinion`, then restart Claude Code.
- replies: a `replies.pages` switch turns report pages off, so answers come in chat only.
- ci: `scripts/check-version.sh` fails a change to the shipped files that keeps the version of the latest `v*` tag.
- connect: a rejected E*Trade verifier code no longer leaves its spent link behind, so the next login gets a new one, and the authorize link now percent-encodes the token (a raw `+` reads as a space).
- core-satellite, stock-screener: a pick revalued after a check left every scenario is no longer held for a rerun. Saving a new baseline records `baseline_checks_from`, and only checks against the current baseline can hold a pick.
- trading, portfolio-analysis, core-satellite, rebalancing: one `confirm` places every order in a preview, sells first, and stops at the first failure. `yes SYMBOL` still places one, and a NO_GO order still needs its own yes.
- trade-journal: on by default on a fresh install, including its pre-buy check. Existing installs keep their recorded choice.
- installer: the skill picker and the extras screen no longer lose a key pressed right after another. Enter could act on the selection from before the last key, which also made a CI test fail now and then.
- trade-review: a deep review of skill against luck. It picks the largest decisions by money moved, researchers rebuild what was public before each, and a grader who sees no results grades them. `decisions.py` rejects evidence dated after a decision, sets each grade against its result and groups the results, `render_decisions.py` builds the page, and `decision_store.py check` re-measures results with the grades frozen.
- tax-aware: a deep comparison of multi-year plans for lot sales, loss harvesting and Roth conversions. Rule checkers confirm each rule against primary sources. `tax_plans.py` runs each plan year by year on cited tables, compares after-tax wealth at one end date and reruns under other assumptions, `render_plans.py` builds the page, and `plan_store.py check` reruns the plans on newer lots. It names no plan to take.
- real-estate: a deep review of one property or market. Research subagents read the documents the person gives and look up comparable sales, rents, taxes, insurance, hazards, permits and local supply, and every calculator input carries a source, a date and a basis. `property_case.py` runs named scenarios through the existing calculators and names the input that moves the result most on the weakest evidence, `render_case.py` builds the page, and `case_store.py check` reruns a saved case with updated inputs. It makes no call on buying and names no price to offer.
- portfolio-analysis: a deep review that asks what single belief a person's financial life depends on most. Research subagents map holdings, fund contents and any income the person mentions to the bets they share, each link with a source and date. `exposure.py` does the dollar math, `render_review.py` builds the page, and `review_store.py check` later re-measures the bets against current holdings, with no new research. It gives no buy or sell calls and no target weights, and personal figures stay out of every search.
- risk-analysis: `stress.py --full-correlation` returns the whole correlation matrix, however many holdings there are.
- dividend-income: money market funds and funds with no public quote no longer count as non-payers. A money market fund's income is its balance times E*Trade's seven-day yield, paid monthly (`income_status: money_market`, `MONEY_MARKET_ESTIMATED`). A 401(k) trust earns the dividends of the ETF tracking the same index, scaled to its price (`lookthrough`, `lookthrough_proxy`, `LOOKTHROUGH_ESTIMATED`); `totals.lookthrough_income` and each month's `lookthrough_income` separate it, since such funds usually keep it inside their price. A holding that still has no data, or a money market fund with no yield, is in no income figure and leaves the yield's denominator, named in `INCOME_UNKNOWN`, which replaces `MISSING_HISTORY`. New totals: `money_market_income`, `lookthrough_income`, `unknown_income_value`, `income_coverage`.
- portfolio-snapshot, risk-analysis, dividend-income, core-satellite: funds with no public data match a tracking ETF by the index in their name, from any provider (S&P 500, total or aggregate US bond, international stock, total US stock), not only the name formats seen so far.
- core-satellite: a 401(k) trust matched to a tracking ETF by name now counts as core, and a broker's cash line as cash, instead of falling out of the mix as `UNCLASSIFIED`. `plan.read_book` carries each position's broker description as `name`.
- portfolio-snapshot: the headline analysis card gets writing guidance, so it reads clearly the first time. A comparison and its likely cause share a sentence, a caveat follows the point it qualifies and gives its reason, and flags are written as plain facts, with a before-and-after example.
- portfolio-snapshot, market-analysis: a headline analysis card at the top of both pages, so the page says what stands out and what to look into first. The model writes it, and `render.py --summary FILE` holds it to 20 words for the headline, 90 for each paragraph and 70 for the folded "What this means for you", rejects the forbidden verbs, and lets links reach only that page's sections. Market Flows reads the accounts first, and leaves holdings off a page others can see or when there was no full read today. The chat reply gains the headline line, which replaces Market Flows' longer chat reading.
- portfolio-snapshot: 401(k) funds with no public quote now count toward the day change. Each borrows its day, 1w and 1m moves from the ETF tracking the same index (`day_change_proxy`), is marked as an estimate on the page and in `DAY_CHANGE_ESTIMATED`, and stays out of the movers. `PARTIAL_QUOTES` no longer fires when the uncovered share rounds to nothing.
- core-satellite: four weighting strategies, `equal` (the default), `market_cap`, `valuation` and `size`, set with `--weighting` or the saved `weighting`. Adding money (`add`, `grow`, plan steps, deposits, `new-pick` with `--amount`) only buys. `run.py rebalance` moves money between picks only on request, keeping the sleeve total and using no cash and no core sales: a pick is trimmed when above target by at least max(25%, $250), and any pick below target can receive the proceeds, in the same account. Picks due for a recheck hold their value (`HELD_FOR_RECHECK`, `DEEP_VALUATION_NEEDED`), a pick with no market cap holds under `market_cap` (`NO_MARKET_CAP`), and the skill re-checks due picks first. A new pick opens at the median pick, capped at 5%. The employer stock can be a pick when it has a saved deep valuation.
- core-satellite: a new pick opens in the trading account that holds the picks, not the one with the most cash, and `--sell SYM[,SYM]` names the core funds that pay for it (sold first, after cash). SPYM and other funds Yahoo labels a sector-less stock with a fund-shaped name count as core, not picks. A sweep fund the broker also reports as account cash (Fidelity's SPAXX) is counted once, not twice. With no employer ticker saved, the run reads two years of trading-account history for equity-plan vest deposits and returns `employer_candidate` (symbol, vest dates, cadence, days to sale) so the skill confirms the ticker instead of asking cold.
- portfolio-snapshot: the holdings table keeps Units, Price and Total in view. Long fund names and holdings spread over several accounts used to push the money columns off the right edge; those text cells now wrap, and the Value column reads Total.
- stock-screener: re-checks no longer wait for the 10-Q. `picks.py check --release FILE` rolls the TTM forward one quarter from the earnings release's GAAP income statement (flag `PRESS_RELEASE_FIGURES`); a recorded release check stays `awaiting_filing`, so the 10-Q check is still due. Saving a new deep valuation over a saved pick keeps its added date and price unless `--date` or `--added-price` is given.
- valuation: `inputs.py` also raises `CORPORATE_ACTION_SUSPECTED` when Yahoo's split record shows an adjustment after the latest annual statement. Yahoo restates share history for splits and spin-offs, so Honeywell's June 2026 spin-off passed the share-count ratio and its pre-spin cash flow was valued against today's company.
- portfolio-snapshot, stock-screener, valuation, trading: holdings are read before any change is discussed. A standing rule (`hooks/portfolio-check.md`, printed when a brokerage is connected) has the model work from a portfolio read taken today, never from the watchlist or pick store alone. A new UserPromptSubmit hook (`hooks/portfolio-freshness.sh`, `freshness.py`) adds one line with the local time and the age of the last read when it was on an earlier day. `snapshot.py` records every full read in `portfolio-last-check.json`.
- stock-screener: saved picks and re-checks. `picks.py` keeps each pick's baseline in the plugin data dir, so it outlives the session scratchpad: a deep pick's valuation (from its case folder, or recovered from a published deep page) and a light pick's fair values with its growth and margin at pick. `check` measures the latest reported quarters from EDGAR against each scenario's path (`track_math.py`) and says which scenario the company is tracking, whether it has left every scenario (the deep valuation is due again), and the return at today's price, without rerunning the valuation. Each check also places the price against the valuation (past the hurdle price, above the central value, above every scenario, below every scenario). A new SessionStart hook (`hooks/picks-summary.sh`) names picks due after earnings, a 15% price move or a crossing into a new price level. The deep picker saves its picks; deep valuation saves a baseline for held or tracked companies.
- trading, portfolio-analysis, connect, onboarding, setup: every confirmation ends the reply with a `### ⚠️ ACTION NEEDED` block that says nothing has happened yet and gives the exact reply for each order (or for the disconnect, profile delete or uninstall), with nothing after it. A yes asked mid-reply was missed in real use.
- stock-screener, valuation: deep-picker fixes. `edgar.py` throttles across processes and retries 429/503; `earnings.py` reads earnings releases from 8-K Item 2.02; `sentiment.py` reports FINRA short-sale volume and dated news; `inputs.py` takes the share count across classes, flags suspected corporate actions, large minority interests and cyclicals (with the latest-year base), weights debt net of cash in the WACC and uses a dated equity risk premium (`--erp`, `ERP_DEFAULT`, `ERP_STALE`); the screener flags large minority interests and corporate actions; deep pages and the picks page lead with the central case. The role briefs fetch from a dated primary-sources catalog before searching, the coordinator writes `context/macro.md`, finalists pass their industry notes into deep valuation, and the search plan keeps 40 in reserve (tasks 1-11).
- valuation, stock-screener: deep modes plan their web searches. Every role brief carries a hard search cap and fetches primary sources first; the coordinator keeps `budget.json` against the session's shared allowance, cuts thread rounds before finalists when it runs short, and reports searches used in the flags.
- stock-screener: deep picker mode. An industry scan and the financial screen run side by side, a lenient `health` preset (with `screen.py --symbols`) drops weak businesses, quick reads score each candidate on quality, direction, tailwind and value, and the finalists get a deep valuation; only those passing the downside gate (`gate.py`) are surfaced as picks on a new page (`render_pick.py`).
- valuation: deep mode. Research subagents read the filings and news, keep a sourced belief ledger, chase the contested beliefs, and value three to five named scenarios segment by segment (`model.py`), with the annualized return at today's price for each (`returns.py`) on a new page (`render_deep.py`).
- valuation: quick mode shows the bear, base and bull annualized return at today's price.
- valuation: deep mode reports what today's price implies, values banks, insurers and utilities on book value and ROE with matching charts and sensitivity axes, and its research follows blind-spot rules (structural-threat checklist, a source arguing the other side, a blind-spot thread each round).

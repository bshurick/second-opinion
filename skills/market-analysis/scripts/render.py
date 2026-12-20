#!/usr/bin/env python3
"""Usage: render.py [--in flows.json] [--indices indices.json] --out page.html [--summary summary.json]

Turns a ``flows.py`` result and/or an ``indices.py`` result (at least one) into one self-contained
interactive HTML page for the Artifact tool: stat tiles at the top (S&P 500 with its 200-week level, VIX and its one-year percentile,
the 10-year yield and the 10y-13w spread, breadth, and one S&P futures tile with each trader class's percentile; a tile whose source delivered nothing is
left out), the headline analysis card under them when ``--summary`` is given (with one optional chart beside
its text: ``index_moves``, ``sector_moves``, ``crowding``, ``trend_gaps`` or ``yield_moves``), a chart of the S&P 500's weekly close with its 50-, 100- and 200-week averages and a table of each gap's level (with ``indices.py --history`` data, range
buttons zoom it to daily closes over the latest week, month, three months or year, and out to weekly closes over 10 and 20 years), an interest rates
chart beside it from ``indices.py --history``'s ``interest_rates`` (fed funds, 2- and 10-year Treasury, 30-year mortgage; range buttons from a week to 20 years), an indices/rates/macro table (each name opens its daily-close chart when the row
carries ``history``), the
positioning block (a crowdedness heatmap of every contract's percentile per trader class, a sortable
contracts table; clicking a contract opens its weekly net-position chart when flows.py ran with
``--history``, else its class table), a sectors table joining sector ETF moves, sector futures
positioning and sector ETF flows (a sector opens its fund's largest holdings from ``indices.py --holdings`` and its price chart), the ETF flow bars with an observations note while the local series
is short, the money-fund line, the short-volume table when present, flags (dead blocks, contracts
missing from the report, funds missing from the finder) and the script's notes. Prints
``{"out", "title", "indices", "contracts", "funds", "flags"}``. Exit 2 on a missing or malformed
input.

The page is a fragment (no html/head/body tags): the Artifact host wraps it. Every number shown comes
from the two JSON files; the page formats and draws, it never recomputes a statistic. The one exception
is ``--summary``: the headline analysis card under the tiles is text the model wrote, which ``summary_card``
holds to its rules. A summary that breaks one is exit 2 and no page is written. Without the flag there is
no card. This page may be shared, so ``for_you`` (the person's holdings) is dropped unless
``portfolio-last-check.json`` shows a full read today; the render still succeeds and the printed JSON
gains ``for_you_dropped``.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))

from second_opinion import output, page, summary_card  # noqa: E402
from second_opinion.live import clock  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

TITLE = "Market Flows"

# The sections a headline analysis link may point to.
TARGETS = ("trend-card", "rates-card", "idx-card", "pos-card", "sec-card", "etf-card", "cash-card", "short-card", "flags-section")

# Charts the summary card can name in its optional "chart" field, drawn beside its text. Each one
# draws figures already in indices.py or flows.py output; none forecasts anything.
CHARTS = ("index_moves", "sector_moves", "crowding", "trend_gaps", "yield_moves")

CHART_SCRIPT = r"""
PAGE.add({draw() {
  const D = window.DATA, F = FA, I = D.indices || {}, W = D.flows || {}, num = SC.num;
  const find = (rows, sym) => (rows || []).find(r => r && r.symbol === sym);
  const p2 = v => num(v) ? (v > 0 ? '+' : '') + v.toFixed(2) + '%' : '—';   // values already in percent units
  const list = xs => xs.length < 3 ? xs.join(' and ') : xs.slice(0, -1).join(', ') + ' and ' + xs[xs.length - 1];
  // "3 of 4 indexes rose. Best: A (+1.00%). Worst: B (-2.00%)."
  const spread = (it, fmt, what) => { const up = it.filter(r => r.v > 0).length, s = [...it].sort((a, b) => b.v - a.v), hi = s[0], lo = s[s.length - 1];
    return `${up} of ${it.length} ${what} rose. Best: ${hi.label} (${fmt(hi.v)}). Worst: ${lo.label} (${fmt(lo.v)}).`; };
  const charts = {
    index_moves: () => {
      const it = [['^GSPC', 'S&P 500'], ['^IXIC', 'Nasdaq'], ['^DJI', 'Dow'], ['^RUT', 'Russell 2000']].map(([s, n]) => [find(I.indices, s), n])
        .filter(([r]) => r && num(r.week_change_pct)).map(([r, n]) => ({label: n, v: r.week_change_pct, tip: `${r.name} ${F.num(r.last, 2)}, day ${p2(r.day_change_pct)}`}));
      if (it.length < 2) return null;
      return {title: 'The week in the major indexes', html: SC.rows(it, p2), lead: spread(it, p2, 'indexes'), note: 'Change over the last five sessions, to the latest close.'};
    },
    sector_moves: () => {
      const it = (I.sectors || []).filter(r => num(r.week_change_pct)).sort((a, b) => b.week_change_pct - a.week_change_pct)
        .map(r => ({label: r.symbol, v: r.week_change_pct, tip: `${r.name}, day ${p2(r.day_change_pct)}`}));
      if (it.length < 2) return null;
      return {title: 'Sector funds over the week', html: SC.rows(it, p2), lead: spread(it, p2, 'sector funds'), note: 'The SPDR sector funds over the last five sessions, from largest gain to largest loss.'};
    },
    crowding: () => {
      const P = W.positioning && !W.positioning.error ? W.positioning : null;
      const es = P && (P.contracts || []).find(c => c.code === '13874A');
      if (!es) return null;
      // the four classes with a structural role, always all four; other reportables is a small mixed group, on the heatmap
      const it = [['asset_managers', 'Asset mgrs', 'asset managers'], ['leveraged_funds', 'Leveraged', 'leveraged funds'], ['dealers', 'Dealers', 'dealers'], ['small_traders', 'Small', 'small traders']]
        .filter(([k]) => num((es.classes[k] || {}).percentile)).map(([k, n, name]) => { const v = es.classes[k].percentile, hot = v <= 10 || v >= 90;
          return {label: n, name, v, hot, color: hot ? 'var(--warn)' : 'var(--s1)', val: `${v.toFixed(0)}${hot ? ' · crowded' : ''}`, tip: `net ${F.num(es.classes[k].net, 0)} contracts, week change ${F.num(es.classes[k].net_change, 0)}`}; });
      if (!it.length) return null;
      const hot = it.filter(r => r.hot);
      return {title: 'S&P 500 futures positioning', html: SC.marks(it, {lo: 0, hi: 100, fmt: v => v.toFixed(0), bands: [[0, 10, 'var(--muted)'], [90, 100, 'var(--muted)']]}),
        lead: hot.length ? `${hot.length} of ${it.length} classes sit in a crowded zone: ${list(hot.map(r => `${r.name} (${r.v.toFixed(0)})`))}.` : `None of the ${it.length} classes sits in a crowded zone.`,
        note: `Each trader class's net position as a percentile of its last ${es.weeks} weeks, report of ${es.report_date}.`};
    },
    trend_gaps: () => {
      const T = I.trend;
      if (!T) return null;
      const it = [['wma_200', '200-week'], ['wma_100', '100-week'], ['wma_50', '50-week']].filter(([k]) => T[k] && num(T[k].gap_pct))
        .map(([k, n]) => ({label: n, v: T[k].gap_pct, tick: T[k].median_gap_pct, bands: num(T[k].band_low_pct) && num(T[k].band_high_pct) ? [[T[k].band_low_pct, T[k].band_high_pct, 'var(--s3)']] : [], tip: `${T[k].level}, percentile ${T[k].percentile}; median ${T[k].median_gap_pct}%`}));
      if (!it.length) return null;
      return {title: 'S&P 500 against its weekly averages', html: SC.marks(it, {fmt: p2}),
        lead: [['wma_200', '200-week'], ['wma_100', '100-week'], ['wma_50', '50-week']].filter(([k]) => T[k] && T[k].level).map(([k, n]) => `${n} ${T[k].level} (percentile ${T[k].percentile})`).join(' · ') + '.',
        note: `The gap from each average, as of ${T.as_of}. The shaded span is the neutral zone, the tick the median gap since 1950. A trend measure, not a valuation.`};
    },
    yield_moves: () => {
      // indices.py gives the change of the yield itself in percent; in basis points that is last - last / (1 + pct / 100), times 100
      const it = [['^IRX', '13-week'], ['^FVX', '5-year'], ['^TNX', '10-year'], ['^TYX', '30-year']].map(([s, n]) => [find(I.rates, s), n])
        .filter(([r]) => r && num(r.last) && num(r.week_change_pct)).map(([r, n]) => ({label: n, v: (r.last - r.last / (1 + r.week_change_pct / 100)) * 100, color: 'var(--s1)', tip: `${r.name} ${F.num(r.last, 3)}%`}));
      if (it.length < 2) return null;
      const bpFmt = v => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} bp`, down = it.filter(r => r.v < 0).length, big = [...it].sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0];
      return {title: 'Treasury yields over the week', html: SC.rows(it, bpFmt), lead: `Yields fell at ${down} of ${it.length} maturities; the ${big.label} moved most (${bpFmt(big.v)}).`,
        note: 'Change in each yield over the last five sessions, in basis points (1 bp = 0.01 percentage point). Bond prices move the other way.'};
    },
  };
  SC.mount(charts);
}});
"""

BODY = """<style>.mtiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(136px,1fr));gap:8px}.mt{border:1px solid var(--ring);border-radius:6px;padding:7px 10px;font-variant-numeric:tabular-nums}.mt .mn{font-size:12px;color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mt .mv{font-size:16px;font-weight:600;margin-top:1px;white-space:nowrap}.mt .md{font-size:11.5px;color:var(--muted);white-space:nowrap}#sectors td:first-child{white-space:normal;min-width:120px}#sectors td:first-child button{text-align:left}#trend-table th,#trend-table td{padding:6px 5px}</style>
<h1>Market Flows</h1>
<p class="sub" id="asof">{{DATES}}</p>
<div id="explain"></div>
<div class="tiles" id="tiles"></div>
{{SUMMARY}}
<section class="card" id="idx-card" data-live-card data-wide><h2>Indices, rates and macro</h2><p class="sub">Where each market closed, then its move over the day · the week. Stock indexes and prices move in percent; Treasury yields move in basis points (1 bp = 0.01 percentage point).</p><div id="indices"></div><p class="note" id="idx-note"></p></section>
<div class="grid2 pair">
<section class="card" id="trend-card" data-static><h2>S&amp;P 500 against its weekly averages</h2><p class="sub" id="trend-sub">The weekly close against its <span class="term" data-term="200-week average" tabindex="0">200-week moving average</span>. The shaded zone is where the 200-week gap is neutral: above it is extended, below it depressed. The 100- and 50-week averages are faint context. The price axis is a log scale, so equal heights are equal percentage moves. The table ranks today's gap to each average against every week since 1950.</p><div id="trend-chart"></div><div class="twrap" id="trend-table" style="margin-top:8px"></div><p class="note" id="trend-note"></p></section>
<section class="card" id="rates-card" data-static hidden><h2>Interest rates</h2><p class="sub" id="rates-sub">Fed funds, the 2- and 10-year Treasury yields and the 30-year mortgage rate, in percent, with each one's change over the range in percentage points.</p><p class="hl-totals" id="rates-summary"></p><div id="rates-chart"></div></section>
</div>
<div class="grid2 pair">
<section class="card" id="sec-card" data-live-card data-static="Flows and positioning"><h2>Sectors</h2><p class="sub" id="sec-sub">Each sector three ways: the sector ETF's price move, the sector futures positioning percentile per trader class, and the sector ETF's net creations as a share of its assets.</p><div class="twrap" id="sectors"></div></section>
<section class="card" id="etf-card" data-static><h2>Fund flows</h2><p class="sub" id="etf-sub">Money that went into or out of each sector's exchange-traded fund (ETF), as a share of the fund's size.</p><div id="etf-bars"></div><p class="note" id="etf-note"></p></section>
</div>
<section class="card" id="pos-card" data-static data-wide><h2 id="pos-h">Positioning</h2><p class="sub" id="pos-sub">Who holds the futures: the net position of each trader class per contract, its change over the week, and where the latest reading sits within the window (0 = most net-short of the window, 100 = most net-long). Click a contract for its history.</p><details class="summary-fold" id="pos-plain" hidden><summary>In plain terms</summary><div id="pos-plain-body"></div></details>
  <h3 id="crowd-h">Crowdedness</h3><p class="sub" id="crowd-sub">Percentile of each class's net position within the window: 0 is the most net-short the class has been, 100 the most net-long. Only crowded readings, at or below 10 or at or above 90, are tinted and named long or short.</p><div id="crowd"></div>
  <div class="twrap" id="positioning" style="margin-top:12px"></div><p class="note" id="pos-note"></p></section>
<div class="grid2 pair">
<section class="card" id="cash-card" data-static><h2>Cash on the sidelines</h2><p class="sub" id="cash-sub">Retail money market fund assets, weekly, over the past year. Rising means cash is leaving risk or being saved; falling means it is being deployed or spent.</p><div id="cash"></div><p class="note" id="cash-note"></p></section>
<section class="card" id="short-card" data-static hidden><h2>Short volume</h2><p class="sub">The share of each day's volume that was sold short, against the symbol's own average over the window. Compare a symbol with itself, not with others.</p><div class="twrap" id="short"></div></section>
</div>
<section data-help="none" id="flags-section" data-static><h2>Flags</h2>""" + page.FLAGS_INTRO + """<ul class="flags" id="flags"></ul><ul class="news" id="notes"></ul></section>
<p class="note">Positioning is futures only and shows how each trader class is positioned, not who owns the cash equities. Asset managers are structurally net long index futures and leveraged funds structurally net short, so each class is read against its own history, not against zero; a crowded reading shows where money leans, not which way prices go next. ETF creations mix investor demand with authorized-participant arbitrage. Nothing here is a forecast or a recommendation. General information at the stated sources and dates, not financial advice.</p>
<noscript><p class="note">JavaScript is off: the tiles, charts and tables are not drawn. The headline figures: {{HEADLINE}}. The full result is embedded in the page as JSON.</p></noscript>
"""

SCRIPT = r"""
PAGE.add((() => {
  const F = FA;
  const g = id => document.getElementById(id);
  const isNum = F.isNum;
  const p1 = v => isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + '%' : '—';   // values already in percent units
  const p0 = v => isNum(v) ? v.toFixed(0) : '—';
  const n0 = v => F.num(v, 0), n2 = v => F.num(v, 2);
  const sgn0 = v => isNum(v) ? (v > 0 ? '+' : '') + F.num(v, 0) : '—';
  const big = v => { if (!isNum(v)) return '—'; const a = Math.abs(v), s = v < 0 ? '-' : ''; return a >= 1e9 ? s + '$' + (a / 1e9).toFixed(2) + 'B' : a >= 1e6 ? s + '$' + (a / 1e6).toFixed(1) + 'M' : s + '$' + F.num(a, 0); };
  const setHtml = (id, html) => { const n = g(id); n.innerHTML = html; F.armTerms(n); };
  const hide = id => { g(id).hidden = true; };
  // dates arrive as YYYY-MM-DD and parse as UTC midnight, so they are formatted in UTC to keep the day
  const dayFmt = x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', timeZone: 'UTC'});
  const fullFmt = x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'});
  const RANGES = [['1 week', 5], ['1 month', 21], ['3 months', 63], ['1 year', 0]];   // sessions of daily closes; 0 is all of them
  // range buttons over a chart: ranges = [[label, draw(box) -> note html]]; the one at `start` draws first
  // a redraw into the same root keeps the range the reader picked and replaces the old observer
  const ranged = (root, ranges, start) => {
    if (root._faRO) root._faRO.disconnect();
    root.innerHTML = '';
    const bar = F.el('div', {class: 'controls', role: 'group', 'aria-label': 'Chart range'}), box = F.el('div'), note = F.el('p', {class: 'note', style: 'margin-top:6px'});
    root.append(bar, box, note);
    let cur = Number.isInteger(root._faRange) && root._faRange < ranges.length ? root._faRange : start, seen = 0;
    const pick = i => { cur = i; root._faRange = i; bar.querySelectorAll('button').forEach((b, j) => b.setAttribute('aria-pressed', j === i ? 'true' : 'false')); note.innerHTML = ranges[i][1](box) || ''; note.hidden = !note.innerHTML; seen = box.clientWidth; };
    ranges.forEach(([label], i) => { const b = F.el('button', {class: 'chip', type: 'button'}, F.esc(label)); b.addEventListener('click', () => pick(i)); bar.appendChild(b); });
    pick(cur);
    // a half-row card draws at its own width so labels stay full size; redraw when that width changes
    const ro = new ResizeObserver(() => { const w = box.clientWidth; if (w && Math.abs(w - seen) > 4) pick(cur); });
    ro.observe(box); root._faRO = ro;
  };
  const wOf = el => Math.max(320, el.clientWidth || 960);
  // x labels on the dates that have a close, so a short range never labels a weekend
  const tickAt = (xs, el) => { const k = Math.min(el && el.clientWidth && el.clientWidth < 520 ? 4 : 6, xs.length); return Array.from({length: k}, (_, i) => xs[Math.round(i * (xs.length - 1) / Math.max(1, k - 1))]); };
  // one formatter for ticks and tooltip: it names the nearest date that has a close, not the cursor's date
  const snapFmt = (xs, fmt) => x => fmt(xs.reduce((b, v) => Math.abs(v - x) < Math.abs(b - x) ? v : b, xs[0]));
  const NAME_BTN = 'font:inherit;font-weight:600;color:inherit;background:none;border:0;padding:0;cursor:pointer;text-decoration:underline dotted var(--muted);text-underline-offset:3px';
  const nameBtn = (key, name) => `<button type="button" data-sym="${F.esc(key)}" style="${NAME_BTN}">${F.esc(name)}</button>`;
  // one row's daily closes with range buttons; h = {name, r (the indices.py row), axis (y format)}
  const priceChart = (root, h) => ranged(root, RANGES.map(([label, n]) => [label, el => { const rows = n ? h.r.history.slice(-n) : h.r.history, xs = rows.map(([d]) => Date.parse(d));
    F.lines(el, {series: [{name: h.name, points: rows.map(([d, c]) => [Date.parse(d), c]), color: F.S[0]}], xIsDate: true, xFmt: snapFmt(xs, n ? dayFmt : fullFmt), xTicks: tickAt(xs, el), endLabels: false, height: 260, width: wOf(el), yFmt: h.axis, aria: `${h.name} daily closes, ${label}`});
    return `Daily closes, ${F.esc(fullFmt(Date.parse(rows[0][0])))} to ${F.esc(fullFmt(Date.parse(rows[rows.length - 1][0])))}.`; }]), RANGES.length - 1);
  const hasHist = r => r && Array.isArray(r.history) && r.history.length > 1;
  // The S&P 500 futures reading in everyday words, folded on the Positioning card under "In plain terms". Each class is read against its own year, never against zero:
  // big institutions are almost always net long index futures and hedge funds net short (often a hedge on stocks
  // they own), so a low percentile is "the least net long of the year", not "short". Fixed phrasings only; the
  // one claim about what a reading has meant rests on the skill's research notes. No forecast.
  const plainReading = c => {
    if (!c || !c.classes) return '';
    const who = [['asset_managers', 'Big institutions (pension funds, insurers, mutual funds)'], ['leveraged_funds', 'Hedge funds'],
      ['small_traders', 'Small traders, the closest public stand-in for individual investors,']];
    const at = k => { const x = c.classes[k]; return x && isNum(x.percentile) && isNum(x.net) ? x : null; };
    const where = x => { const lng = x.net >= 0, p = x.percentile, side = lng ? 'net long' : 'net short';
      if (p >= 90) return lng ? 'are the most net long they have been in a year' : `are the least net short they have been in a year, though still ${side}`;
      if (p <= 10) return lng ? `are the least net long they have been in a year, though still ${side}` : 'are the most net short they have been in a year';
      return `sit mid-range for their year (${p.toFixed(0)} of 100), ${side}`; };
    const lines = who.filter(([k]) => at(k)).map(([k, name]) => `${name} ${where(at(k))}.`);
    if (!lines.length) return '';
    // "leaning in" is the most bullish end of a class's own year: high percentile, whatever the sign
    const am = at('asset_managers'), short = {leveraged_funds: 'hedge funds', small_traders: 'small traders'};
    const others = Object.keys(short).map(k => [k, at(k)]).filter(([, x]) => x);
    const hi = x => x.percentile >= 90, lo = x => x.percentile <= 10, names = f => others.filter(([, x]) => f(x)).map(([k]) => short[k]).join(' and ');
    let together = '';
    if (am && lo(am) && names(hi)) together = `Put together: the slow institutional money sits at the least bullish end of its year while ${names(hi)} sit at the most bullish end of theirs.`;
    else if (am && hi(am) && names(lo)) together = `Put together: the slow institutional money sits at the most bullish end of its year while ${names(lo)} sit at the least bullish end of theirs.`;
    else if ([am, ...others.map(([, x]) => x)].filter(Boolean).every(hi)) together = 'Put together: every one of these classes sits at the most bullish end of its own year at once.';
    else if ([am, ...others.map(([, x]) => x)].filter(Boolean).every(lo)) together = 'Put together: every one of these classes sits at the least bullish end of its own year at once.';
    return `<p>${F.esc(lines.join(' '))}</p>` + (together ? `<p>${together}</p>` : '') + `<p class="muted">CFTC report of ${F.esc(c.report_date || '—')}.</p>`; };
  // what any reading means: the Positioning card's ⓘ
  const plainAbout = '<p>Net long means a group\'s futures gain when the S&amp;P 500 rises; net short means they gain when it falls. For hedge funds, net short is often a hedge on stocks they own.</p>' +
    '<p>In older S&amp;P 500 futures data, when large speculators (the group closest to today\'s hedge funds) held their most extreme positions, prices more often kept moving their way than turned against them. Other studies find these positions mostly follow recent price moves rather than predict them.</p>' +
    '<p>No published study we found tests what it means when institutions and smaller traders sit at opposite ends.</p>' +
    '<p>This is futures only, not who owns the shares, and none of it is a forecast.</p>';
  const CLASSES = [['asset_managers', 'Asset managers', 'asset managers'], ['leveraged_funds', 'Leveraged funds', 'leveraged funds'], ['dealers', 'Dealers', 'dealers'], ['other_reportables', 'Other reportables', 'other reportables'], ['small_traders', 'Small traders', 'small traders']];
  const classLabel = ([, label, term]) => term ? F.term(term, label) : F.esc(label);
  const pctCls = v => isNum(v) ? (v >= 90 || v <= 10 ? 'neg' : '') : '';
  const find = (list, sym) => (list || []).find(r => r.symbol === sym);
  // what draw() last built, for the listeners bind() sets once
  let HIST = {}, byCode = {}, secRows = [], idxNoted = false;
  const bind = () => {
    Object.assign(F.glossary, {
      'asset managers': ['Pensions, insurers, endowments and mutual funds: the slow institutional money, which is usually net long stock index futures.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'leveraged funds': ['Hedge funds and commodity trading advisers, which are usually net short index futures as a hedge against the stocks they own.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'dealers': ['Banks and broker-dealers that sell futures to clients and hedge the other side; their position is the mirror of everyone else.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'other reportables': ['Large traders the CFTC requires to report who fit none of the other groups, such as corporate treasuries and proprietary trading firms; a small, mixed group with no structural lean.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'small traders': ['Positions too small for the CFTC to require reporting; the closest public proxy for retail.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'net position': ['Contracts held long minus contracts held short by a trader class.', 'https://www.investopedia.com/terms/n/net-position.asp'],
      'open interest': ['The number of futures contracts outstanding; every contract has one long and one short.', 'https://www.investopedia.com/terms/o/openinterest.asp'],
      's&p futures percentile': ['Where each trader class\'s net position in S&P 500 futures sits within its own last 52 weeks: 0 is its most net-short, 100 its most net-long.', 'https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm'],
      'percentile': ['Where the latest reading sits within the window: 0 is the lowest of the window, 100 the highest.', 'https://www.investopedia.com/terms/p/percentile.asp'],
      'crowded': ['A position near the extreme of its own history, so many traders are on the same side. It shows where money leans, not which way prices go next.', 'https://www.investopedia.com/terms/c/crowdedtrade.asp'],
      'creation': ['Large investors exchange baskets of stocks for new ETF shares (creation) or hand shares back for the stocks (redemption); the change in shares outstanding is the fund\'s net flow.', 'https://www.investopedia.com/terms/c/creationunit.asp'],
      'money market fund': ['A fund that holds very short-term, safe debt and works like cash that earns interest.', 'https://www.investopedia.com/terms/m/money-marketfund.asp'],
      'short volume': ['The share of a day\'s trading that was a short sale; in ETFs it is mostly market makers hedging, so compare a symbol only with its own history.', 'https://www.investopedia.com/terms/s/shortsale.asp'],
      'yield spread': ['The difference between a long and a short Treasury yield; below zero (inverted) has historically preceded recessions, with long and variable lags.', 'https://www.investopedia.com/terms/y/yieldspread.asp'],
      'breadth': ['How many stocks or sectors are joining a move; a rise carried by few names is narrow.', 'https://www.investopedia.com/terms/m/market_breadth.asp'],
      'moving average': ['The average weekly close over the last 50, 100 or 200 weeks (about one, two and four years; 50 weeks is close to the 200-day average). The gap says how far price has run from its own trend; it is not a valuation and has said little about returns that followed.', 'https://www.investopedia.com/terms/m/movingaverage.asp'],
      '200-week average': ['The average weekly close over about four years, a long-term trend line. It is known from a line attributed to Charlie Munger, that quality stocks bought near it beat the market. The S&P 500 has closed below it about one week in six since 1950, mostly in bear markets. Read the gap against its typical size, not against zero.', 'https://www.investopedia.com/terms/m/movingaverage.asp'],
      'time below': ['The share of weeks since 1950 that the S&P 500 closed below this average. Closes below the long averages are rare and have mostly come in bear markets.', 'https://www.investopedia.com/terms/m/movingaverage.asp'],
      'vix': ['The market\'s expected volatility over the next 30 days, implied by S&P 500 option prices; high means fear.', 'https://www.investopedia.com/terms/v/vix.asp'],
    });
    // the walkthrough highlights each part in turn; the tour runs its steps in page order, whatever the arrangement
    FA.explain(g('explain'), '<p>Who is moving money where, from public reports rather than price and volume, beside the market\'s level and mood.</p>', false, [
      {target: '#tiles', title: 'The market at a glance', html: '<p>The S&amp;P 500 against its 200-week average, the VIX, the 10-year yield, breadth, and how each trader class sits in S&amp;P 500 futures.</p>'},
      {target: '#summary-card', title: 'The analysis', html: '<p>Written when the page was built: what stands out today and what to look into. Its links jump to the card they name.</p>'},
      {target: '#idx-card', title: 'Indices, rates and macro', html: '<p>Each market\'s last value and its day · week move. Yields move in basis points. Click an underlined name for a year of closes.</p>'},
      {target: '#sec-card', title: 'Sectors three ways', html: '<p>Each sector fund\'s price move beside its futures positioning and its fund flow, so you can see where they agree. Click a sector for its largest holdings and its chart.</p>'},
      {target: '#etf-card', title: 'Fund flows', html: `<p>Money into a sector fund runs right of the centre line, money out runs left. ${FA.term('creation', 'Creations')} mix investor demand with arbitrage, so the 5- and 20-reading sums say more than one day.</p>`},
      {target: '#pos-card', title: 'Positioning', html: `<p>How ${FA.term('asset managers')}, ${FA.term('leveraged funds')} and ${FA.term('small traders')} sit in futures. Read each against its own ${FA.term('percentile')}, not against zero: asset managers are always net long index futures and leveraged funds net short. At or below 10, or at or above 90, a position is ${FA.term('crowded')}.</p><p>The report is Tuesday's positions, released Friday.</p>`},
      {target: '#trend-card', title: 'The S&P 500 against its trend', html: '<p>The weekly close against its 50-, 100- and 200-week averages, with the neutral zone shaded. The gaps measure how far price has run from its trend, not what it is worth.</p>'},
      {target: '#rates-card', title: 'Interest rates', html: '<p>Fed funds, the 2- and 10-year Treasury yields and the 30-year mortgage rate. FRED posts the Treasury yields a day late, so the 10-year line ends at today\'s quote.</p>'},
      {target: '#cash-card', title: 'Cash on the sidelines', html: `<p>Retail ${FA.term('money market fund')} balances, weekly. The Fed publishes them monthly, so the latest week can be six weeks old.</p>`},
      {target: '.card-help', title: 'Explain any card', html: '<p>The ⓘ beside a card\'s title explains the card and its terms. A word with a dotted underline shows its definition when you hover it.</p>'},
      {target: '#flags-section', title: 'Flags', html: '<p>Notes about the data: where a figure rests on an estimate, a default or missing data. Every block carries its own date, because the sources lag by a day, a week or a month.</p>'},
    ]);
    g('indices').addEventListener('click', e => { const b = e.target.closest('button[data-sym]'), h = b && HIST[b.dataset.sym]; if (!h) return; const r = h.r;
      const [day] = h.chg(r, 'day_change_pct'), [week] = h.chg(r, 'week_change_pct'), [year] = h.chg(r, 'change_1y_pct');
      const box = F.modal(`<h3>${F.esc(h.name)}</h3><p class="sub">${r.symbol ? F.esc(r.symbol) + ' · ' : ''}last ${h.val(r.last)} · day ${day} · week ${week}</p><div id="i-chart"></div><dl class="kv"><dt>High over the period</dt><dd>${h.val(r.high_1y)}</dd><dt>Low over the period</dt><dd>${h.val(r.low_1y)}</dd><dt>Change over the period</dt><dd>${year}</dd><dt>Period</dt><dd>${r.history.length} daily closes, ${F.esc(fullFmt(Date.parse(r.history[0][0])))} to ${F.esc(fullFmt(Date.parse(r.history[r.history.length - 1][0])))}</dd></dl>`);
      priceChart(box.querySelector('#i-chart'), h); });
    g('positioning').addEventListener('click', e => { const tr = e.target.closest('tr[data-code]'); if (!tr) return; const c = byCode[tr.dataset.code]; if (!c) return;
      const box = F.modal(`<h3>${F.esc(c.label)}</h3><p class="sub">${F.esc(c.name)} · report of ${F.esc(c.report_date)} · ${FA.term('open interest', 'open interest')} ${n0(c.open_interest)} (${sgn0(c.open_interest_change)} on the week) · ${c.weeks} weeks in window</p><div id="m-chart"></div><div class="twrap" id="m-table" style="margin-top:10px"></div>`);
      const hist = c.history || [];
      if (hist.length > 1) F.lines(box.querySelector('#m-chart'), {series: CLASSES.filter(k => k[0] !== 'other_reportables').map(([k, label], i) => ({name: label, color: F.S[i % 8], points: hist.map(h => [Date.parse(h.date), h[k]])})), xIsDate: true, zeroLine: true, height: 240, yFmt: v => n0(v), aria: `${c.label} net positioning by trader class`});
      else box.querySelector('#m-chart').innerHTML = '<p class="muted">Run flows.py with --history to chart the weekly series.</p>';
      box.querySelector('#m-table').innerHTML = '<table><thead><tr><th class="l">Class</th><th>Long</th><th>Short</th><th>Net</th><th>Week</th><th>% of OI</th><th>Percentile</th></tr></thead><tbody>' + CLASSES.map(cl => { const v = c.classes[cl[0]]; return `<tr><td class="l">${classLabel(cl)}</td><td>${n0(v.long)}</td><td>${n0(v.short)}</td><td class="${F.cls(v.net)}">${sgn0(v.net)}</td><td class="${F.cls(v.net_change)}">${sgn0(v.net_change)}</td><td>${isNum(v.net_pct_oi) ? v.net_pct_oi.toFixed(1) + '%' : '—'}</td><td class="${pctCls(v.percentile)}">${p0(v.percentile)}</td></tr>`; }).join('') + '</tbody></table>';
      F.armTerms(box); });
    g('sectors').addEventListener('click', e => { const b = e.target.closest('button[data-sym]'), sr = b && secRows.find(x => x.ticker === b.dataset.sym && x.more); if (!sr) return; const s = sr.src, top = s.top_holdings || [];
      const shown = top.reduce((a, t) => a + (isNum(t.weight_pct) ? t.weight_pct : 0), 0), wmax = Math.max(...top.map(t => t.weight_pct || 0), 1);
      const box = F.modal(`<h3>${F.esc(s.name)}</h3><p class="sub">${F.esc(s.symbol)}, the sector's exchange-traded fund · last ${n2(s.last)} · day ${p1(s.day_change_pct)} · week ${p1(s.week_change_pct)}</p>` +
        (top.length ? `<h4 style="margin:12px 0 4px;font-size:13px">Largest ${top.length} holdings</h4><div class="twrap"><table><thead><tr><th class="l">Holding</th><th class="l">Ticker</th><th>Share of fund</th><th class="l" style="width:35%"></th></tr></thead><tbody>` +
          top.map(t => `<tr><td class="l">${F.esc(t.name)}</td><td class="l muted">${F.esc(t.symbol)}</td><td>${isNum(t.weight_pct) ? t.weight_pct.toFixed(2) + '%' : '—'}</td><td class="l"><div style="height:8px;border-radius:2px;background:${F.S[0]};width:${isNum(t.weight_pct) ? Math.max(1, t.weight_pct / wmax * 100).toFixed(1) : 0}%"></div></td></tr>`).join('') +
          `</tbody></table></div><p class="note" style="margin-top:6px">These ${top.length} holdings make up ${shown.toFixed(1)}% of the fund. Source: Yahoo Finance, which gives the list no date.</p>` : '<p class="muted">No holdings list came with this run. Run indices.py with --holdings to add it.</p>') +
        (hasHist(s) ? '<h4 style="margin:14px 0 4px;font-size:13px">Fund price</h4><div id="s-chart"></div>' : ''));
      if (hasHist(s)) priceChart(box.querySelector('#s-chart'), {name: s.symbol, r: s, axis: n2}); });
  };
  const draw = () => {
    const D = window.DATA, I = D.indices || null, W = D.flows || null;
    const pos = W && W.positioning && !W.positioning.error ? W.positioning : null;
    const etf = W && W.etf_flows && !W.etf_flows.error ? W.etf_flows : null;
    const cash = W && W.cash && !W.cash.error ? W.cash : null;
    const shortv = W && W.short_volume && !W.short_volume.error ? W.short_volume : null;
    const contracts = pos ? pos.contracts || [] : [];
    byCode = {}; contracts.forEach(c => { byCode[c.code] = c; });
    // tiles
    const tiles = [];
    // a live cell: the live layer animates it when a tick changes its text
    const cell = (sym, field, text) => `<span data-live="${F.esc(sym)}" data-field="${field}">${text}</span>`;
    if (I) {
      const spx = find(I.indices, '^GSPC'), vix = find(I.indices, '^VIX'), tnx = find(I.rates, '^TNX');
      const t200 = I.trend && I.trend.wma_200;
      if (spx) tiles.push(['S&P 500', cell('^GSPC', 'last', n2(spx.last)), `day ${p1(spx.day_change_pct)} · week ${p1(spx.week_change_pct)}${t200 && isNum(t200.gap_pct) ? ` · ${FA.term('200-week average', '200-week')} ${F.esc(t200.level)} (${t200.gap_pct >= 0 ? '+' : ''}${t200.gap_pct.toFixed(1)}%)` : ''}`]);
      if (vix) tiles.push([FA.term('vix', 'VIX'), cell('^VIX', 'last', n2(vix.last)), `1-year ${FA.term('percentile')} ${isNum(I.vix_percentile_1y) ? p0(I.vix_percentile_1y * 100) : '—'} · day ${p1(vix.day_change_pct)}`]);
      if (tnx && isNum(tnx.last)) tiles.push(['10-year yield', cell('^TNX', 'last', n2(tnx.last) + '%'), `10y−13w ${FA.term('yield spread', 'spread')} ${isNum((I.spreads || {})['10y_13w']) ? n2(I.spreads['10y_13w']) + ' pts' : '—'}`]);
      if (I.breadth) tiles.push([FA.term('breadth', 'Breadth'), `${I.breadth.sectors_above_50sma ?? '—'} of ${I.breadth.sectors_total ?? '—'}`, `sectors above 50-day average · RSP−SPY 1m ${p1(I.breadth.rsp_spy_1m)}`]);
    }
    const es = byCode['13874A'];
    // one positioning tile: where each class's S&P futures net position sits in its own year
    if (es) { const c = es.classes; tiles.push([FA.term('s&p futures percentile', 'S&P futures percentile'), `${p0(c.asset_managers.percentile)} · ${p0(c.leveraged_funds.percentile)} · ${p0(c.small_traders.percentile)}`, `${FA.term('asset managers')} · ${FA.term('leveraged funds')} · ${FA.term('small traders')}, report of ${F.esc(es.report_date || '—')}`]); }
    setHtml('tiles', tiles.map(([k, v, d]) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`).join(''));
    // indices table
    if (I) {
      // grouped by grain, each value carrying its own unit; yield moves in basis points
      const MACRO = [['gold', 'Gold', '$'], ['oil', 'WTI crude', '$'], ['dollar', 'US dollar index', ''], ['bitcoin', 'Bitcoin', '$'], ['vix_3m', 'VIX 3-month', '']];
      const bp = (last, pct) => isNum(last) && isNum(pct) ? last - last / (1 + pct / 100) : null;   // pct is the change of the yield itself
      const bpFmt = v => isNum(v) ? `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)} bp` : '—';
      const money = (v, cur) => isNum(v) ? cur + F.num(v, v >= 1000 ? 0 : 2) : '—';
      // a row with daily closes (indices.py --history) gets a name button that opens its chart
      HIST = {};
      const pctChg = (r, k) => [p1(r[k]), F.cls(r[k])], bpChg = (r, k) => { const v = bp(r.last, r[k]); return [bpFmt(v), F.cls(v)]; };
      const row = (r, name, val, chg) => { const key = r.symbol || name, [day, dayCls] = chg(r, 'day_change_pct'), [week, weekCls] = chg(r, 'week_change_pct');
        if (hasHist(r)) HIST[key] = {r, name, val, chg, axis: val === n2 && isNum(r.last) && Math.abs(r.last) >= 1000 ? n0 : val};
        const live = r.symbol ? ` data-live="${F.esc(r.symbol)}"` : '';
        return `<div class="mt"><div class="mn">${HIST[key] ? nameBtn(key, name) : F.esc(name)}</div><div class="mv"${live} data-field="last">${val(r.last)}</div><div class="md"><span class="${dayCls}"${live} data-field="day">${day.replace(' bp', '')}</span> · <span class="${weekCls}"${live} data-field="week">${week}</span></div></div>`; };
      const groups = [
        ['Stocks and volatility', (I.indices || []).map(r => row(r, r.name, n2, pctChg))],
        ['Treasury yields', (I.rates || []).map(r => row(r, r.name, v => isNum(v) ? v.toFixed(2) + '%' : '—', bpChg))],
        ['Commodities, currency and crypto', MACRO.filter(([k]) => (I.macro || {})[k]).map(([k, name, cur]) => row(I.macro[k], name, cur ? v => money(v, cur) : n2, pctChg))]];
      // one flat grid in group order (stocks, Treasury yields, then commodities, currency and crypto): the names carry the kind
      setHtml('indices', `<div class="mtiles">${groups.flatMap(([, rs]) => rs).join('')}</div>`);
      const sp = I.spreads || {};
      setHtml('idx-note', `${FA.term('yield spread', 'Spreads')} (pts): 10y−13w ${n2(sp['10y_13w'])} · 5y−13w ${n2(sp['5y_13w'])} · 30y−5y ${n2(sp['30y_5y'])} · 30y−13w ${n2(sp['30y_13w'])}${I.breadth ? ` · ${FA.term('breadth', 'breadth')}: RSP−SPY 3m ${p1(I.breadth.rsp_spy_3m)}` : ''} · as of ${F.esc(I.as_of || '—')}`);
      if (Object.keys(HIST).length && !idxNoted) { idxNoted = true;
        g('idx-card').querySelector('p.sub').append(' Click an underlined name for its chart of daily closes over the past year.'); }
    } else hide('idx-card');
    // positioning
    if (contracts.length) {
      setHtml('pos-h', `${FA.term('net position', 'Positioning')} · report of ${F.esc(pos.report_date || '—')}`);
      setHtml('crowd-h', FA.term('crowded', 'Crowdedness'));
      const plain = plainReading(byCode['13874A']);
      g('pos-plain').hidden = !plain; if (plain) setHtml('pos-plain-body', plain);
      // colour marks crowdedness only, never good or bad: one plain shade between 10 and 90, the warning tint at either end
      const side = v => v >= 90 ? 'long' : v <= 10 ? 'short' : '';
      F.heatmap(g('crowd'), {rows: contracts.map(c => c.label), cols: CLASSES.map(c => c[1]), values: contracts.map(c => CLASSES.map(([k]) => isNum(c.classes[k].percentile) ? c.classes[k].percentile : null)),
        color: v => side(v) ? 'color-mix(in oklab, var(--warn) 45%, var(--grid))' : 'var(--surface)', fmt: v => `${v.toFixed(0)}${side(v) ? ' ' + side(v) : ''}`});
      g('crowd').querySelectorAll('thead th').forEach((th, i) => { const cl = CLASSES[i - 1]; if (cl) th.innerHTML = classLabel(cl); });
      F.armTerms(g('crowd'));
      const rows = contracts.map(c => ({code: c.code, label: c.label, group: c.group, report_date: c.report_date, weeks_behind: c.weeks_behind, open_interest: c.open_interest,
        am_net: c.classes.asset_managers.net, am_chg: c.classes.asset_managers.net_change, am_pct: c.classes.asset_managers.percentile,
        lev_net: c.classes.leveraged_funds.net, lev_chg: c.classes.leveraged_funds.net_change, lev_pct: c.classes.leveraged_funds.percentile,
        sm_net: c.classes.small_traders.net, sm_chg: c.classes.small_traders.net_change, sm_pct: c.classes.small_traders.percentile}));
      // numbers stay plain; a crowded percentile carries the one tag, so colour never means a sign
      const pctl = v => isNum(v) ? `${p0(v)}${side(v) ? ` <span class="pill" style="background:color-mix(in oklab, var(--warn) 25%, transparent);color:var(--warn)">crowded ${side(v)}</span>` : ''}` : '—';
      const cols = [{key: 'label', label: 'Contract', left: true, fmt: (v, r) => `<b>${F.esc(v)}</b>${isNum(r.weeks_behind) && r.weeks_behind > 0 ? ` <span class="muted">(${r.weeks_behind}w behind)</span>` : ''}`}, {key: 'group', label: 'Group', fmt: F.esc}, {key: 'open_interest', label: 'Open interest', fmt: n0},
        {key: 'am_net', label: 'AM net', fmt: sgn0}, {key: 'am_pct', label: 'AM pctl', fmt: pctl}, {key: 'am_chg', label: 'AM week', fmt: sgn0},
        {key: 'lev_net', label: 'LEV net', fmt: sgn0}, {key: 'lev_pct', label: 'LEV pctl', fmt: pctl}, {key: 'lev_chg', label: 'LEV week', fmt: sgn0},
        {key: 'sm_net', label: 'Small net', fmt: sgn0}, {key: 'sm_pct', label: 'Small pctl', fmt: pctl}, {key: 'sm_chg', label: 'Small week', fmt: sgn0}];
      const root = g('positioning');
      F.table(root, cols, rows, {sortKey: 'open_interest', keep: true, onDraw: vis => { root.querySelectorAll('tbody tr').forEach((tr, i) => { tr.dataset.code = vis[i].code; tr.classList.add('clickable'); }); }});
      root.querySelectorAll('th[data-key]').forEach(th => { const m = {open_interest: FA.term('open interest', 'Open interest'), am_net: FA.term('asset managers', 'AM net'), lev_net: FA.term('leveraged funds', 'LEV net'), sm_net: FA.term('small traders', 'Small net')}; if (m[th.dataset.key]) th.innerHTML = m[th.dataset.key]; });
      F.armTerms(root);
      setHtml('pos-note', `${contracts.length} contracts · window ${pos.weeks ?? '—'} weeks · "pctl" is each class's ${FA.term('percentile')} within the window; at or below 10 or at or above 90 it is tagged ${FA.term('crowded')} short or long · "behind" marks a contract the CFTC last reported that many weeks before the newest report (thin sector futures drop out when open interest is small)`);
    } else { hide('pos-card'); }
    // sectors: ETF move (indices), futures positioning (flows), ETF flows (flows)
    secRows = [];
    const secName = c => c.label.replace(/ sector$/, '').toLowerCase();
    const sectorFut = {}; contracts.filter(c => c.group === 'sector').forEach(c => { sectorFut[secName(c)] = c; });
    const fundBy = {}; (etf ? etf.funds || [] : []).forEach(f => { fundBy[String(f.name).toLowerCase()] = f; });
    const names = new Set([...(I ? (I.sectors || []).map(s => String(s.name).toLowerCase()) : []), ...Object.keys(sectorFut), ...Object.keys(fundBy).filter(n => n !== 'spdr s&p 500 etf')]);
    names.forEach(n => { const s = I ? (I.sectors || []).find(x => String(x.name).toLowerCase() === n) : null; const c = sectorFut[n]; const f = fundBy[n];
      secRows.push({sector: (s && s.name) || (f && f.name) || (c && c.label.replace(/ sector$/, '')), ticker: (s && s.symbol) || (f && f.ticker) || '—', day: s ? s.day_change_pct : null, week: s ? s.week_change_pct : null,
        am_pct: c ? c.classes.asset_managers.percentile : null, lev_pct: c ? c.classes.leveraged_funds.percentile : null, sm_pct: c ? c.classes.small_traders.percentile : null, behind: c ? c.weeks_behind : null,
        flow5: f ? f.flow_5d_pct_aum : null, flow20: f ? f.flow_20d_pct_aum : null, obs: f ? f.observations : null, src: s, more: !!s && (hasHist(s) || (s.top_holdings || []).length > 0)}); });
    if (secRows.length) {
      F.table(g('sectors'), [{key: 'sector', label: 'Sector', left: true, fmt: (v, r) => `${r.more ? nameBtn(r.ticker, v) : `<b>${F.esc(v)}</b>`} <span class="muted">${F.esc(r.ticker)}</span>`}, {key: 'day', label: 'Day', fmt: p1, cls: F.cls}, {key: 'week', label: 'Week', fmt: p1, cls: F.cls},
        {key: 'am_pct', label: 'AM', fmt: (v, r) => p0(v) + (isNum(r.behind) && r.behind > 0 ? ` <span class="muted">(${r.behind}w)</span>` : ''), cls: pctCls}, {key: 'lev_pct', label: 'LEV', fmt: p0, cls: pctCls}, {key: 'sm_pct', label: 'Small', fmt: p0, cls: pctCls},
        {key: 'flow20', label: 'Flow, 20 rd', fmt: (v, r) => isNum(v) ? p1(v) : (isNum(r.obs) ? `<span class="muted">${r.obs} rd</span>` : '—'), cls: F.cls}], secRows, {sortKey: 'week', keep: true});
      setHtml('sec-sub', `Each sector three ways: the sector ETF's price move, the sector futures ${FA.term('percentile')} per trader class (${FA.term('asset managers', 'AM')}, ${FA.term('leveraged funds', 'LEV')}, ${FA.term('small traders', 'Small')}), and the sector ETF's net ${FA.term('creation', 'creations')} over its last 20 recorded readings (rd) as a share of the fund's size; Fund flows beside it draws the last 5 with their dates. A count of readings recorded stands in when a flow cannot be computed yet.${secRows.some(r => r.more) ? ' Click a sector for its fund\'s largest holdings and price chart.' : ''}`);

    } else hide('sec-card');
    // fund flow bars: money in to the right of a centre line, money out to the left, sized by share of the fund
    if (etf) {
      const funds = etf.funds || [];
      const withFlow = funds.filter(f => isNum(f.flow_5d_pct_aum)).sort((x, y) => y.flow_5d_pct_aum - x.flow_5d_pct_aum);
      const IN = F.S[0], OUT = F.S[1];
      const day = d => F.esc(fullFmt(Date.parse(d)));
      const days = n => isNum(n) ? ` (${n} day${n === 1 ? '' : 's'})` : '';
      const inOut = v => isNum(v) ? `${big(Math.abs(v))} ${v >= 0 ? 'in' : 'out'}` : '—';
      const share = v => isNum(v) ? `${Math.abs(v).toFixed(1)}% of the fund` : '—';
      // the window a flow covers; a result from before the dates were carried falls back to the count of readings
      const span = (f, k) => f[`flow_${k}_from`] ? `${day(f[`flow_${k}_from`])} to ${day(f.as_of)}${days(f[`flow_${k}_span_days`])}` : null;
      const windows = [...new Set(withFlow.map(f => span(f, '5d')))];
      const common = windows.length === 1 ? windows[0] : null;
      if (withFlow.length) {
        const max = Math.max(...withFlow.map(f => Math.abs(f.flow_5d_pct_aum)), 1e-9);
        const COLS = 'display:grid;grid-template-columns:minmax(120px,1.4fr) 3fr 58px 78px;gap:10px;align-items:center;font-size:13px;padding:3px 0';
        const root = g('etf-bars'); root.innerHTML = '';
        root.appendChild(F.el('div', {style: COLS + ';color:var(--muted);font-size:11px;letter-spacing:.05em;text-transform:uppercase'},
          `<span>Fund</span><span style="display:flex;justify-content:space-between"><span>← money out</span><span>money in →</span></span><span style="text-align:right">Of fund</span><span style="text-align:right">Dollars</span>`));
        withFlow.forEach(f => { const v = f.flow_5d_pct_aum, w = (50 * Math.abs(v) / max).toFixed(1), tone = v >= 0 ? 'pos' : 'neg';
          const row = F.el('div', {style: COLS}, `<span><b>${F.esc(f.ticker)}</b> ${F.esc(f.name)}</span>` +
            `<div style="position:relative;height:14px;background:var(--grid);border-radius:3px"><div style="position:absolute;top:0;bottom:0;${v >= 0 ? 'left:50%' : 'right:50%'};width:${w}%;min-width:2px;background:${v >= 0 ? IN : OUT};border-radius:${v >= 0 ? '0 3px 3px 0' : '3px 0 0 3px'}"></div><div style="position:absolute;top:-3px;bottom:-3px;left:50%;width:1px;background:var(--muted)"></div></div>` +
            `<span class="${tone}" style="text-align:right;font-variant-numeric:tabular-nums">${p1(v)}</span><span style="text-align:right;font-variant-numeric:tabular-nums;color:var(--ink2)">${isNum(f.flow_5d_usd) ? (f.flow_5d_usd < 0 ? '−' : '+') + big(Math.abs(f.flow_5d_usd)) : '—'}</span>`);
          const w5 = span(f, '5d'), w20 = span(f, '20d'), w1 = span(f, '1d');
          F.bindTip(row, `<b>${F.esc(f.ticker)}</b> ${F.esc(f.name)}<br>${w5 || 'Last five readings'}: <b>${inOut(f.flow_5d_usd)}</b>, ${share(f.flow_5d_pct_aum)}` +
            (w20 && w20 !== w5 ? `<br>Longer window, ${w20}: ${inOut(f.flow_20d_usd)}, ${share(f.flow_20d_pct_aum)}` : '') +
            (isNum(f.flow_1d_usd) && w1 !== w5 ? `<br>Since the reading before${f.flow_1d_from ? `, ${day(f.flow_1d_from)}` : ''}${days(f.flow_1d_span_days)}: ${inOut(f.flow_1d_usd)}` : '') +
            `<br><span style="color:var(--ink2)">Fund size ${big(f.aum_usd)} on ${day(f.as_of)}</span>`);
          root.appendChild(row); });
        root.appendChild(F.el('div', {class: 'legend'}, `<span><i style="background:${IN}"></i>Money in: investors added to the fund</span><span><i style="background:${OUT}"></i>Money out: investors withdrew</span>`));
        setHtml('etf-sub', `Money that went into or out of each fund ${common ? `from ${common}` : 'over its last five recorded readings'}, as a share of the fund's size. The longest bar is the largest move, and funds are in order from most money in to most money out. Hover a row for the dates and dollars.`);
      } else g('etf-bars').innerHTML = '<p class="muted">No flows yet: a flow needs two recorded readings, and each run of this page records one per day.</p>';
      const groups = {}; funds.forEach(f => { const k = `${f.observations}|${f.first_observation}`; (groups[k] = groups[k] || []).push(f.ticker); });
      const history = Object.entries(groups).map(([k, tickers]) => { const [n, since] = k.split('|'); const who = tickers.length === funds.length ? '' : tickers.map(F.esc).join(', ') + ': '; return `${who}${n} reading${n === '1' ? '' : 's'} recorded since ${day(since)}`; }).join('; ');
      setHtml('etf-note', `How this is measured: each run of this page records every fund's share count from State Street. More shares means money came in (${FA.term('creation', 'a creation')}); fewer means money went out. The dollar figure is the change in shares times the share price. A window is the last five recorded readings, not five trading days, so its length depends on how often the page is run.${history ? ' ' + history[0].toUpperCase() + history.slice(1) + '.' : ''}${(etf.unavailable || []).length ? ' State Street listed no data for ' + etf.unavailable.map(F.esc).join(', ') + '.' : ''}`);
    } else hide('etf-card');
    // cash line
    if (cash) {
      const obs = (cash.observations || []).filter(o => isNum(o.value));
      if (obs.length > 1) F.lines(g('cash'), {series: [{name: 'Retail money funds', color: F.S[2], area: true, points: obs.map(o => [Date.parse(o.date), o.value])}], xIsDate: true, height: 220, width: wOf(g('cash')), endLabels: false, yFmt: v => '$' + n0(v) + 'B', aria: 'Retail money market fund assets'});
      else g('cash').innerHTML = `<p class="muted">Latest ${F.esc(cash.date || '—')}: $${n0(cash.latest)}B.</p>`;
      setHtml('cash-note', `${F.esc(cash.name || cash.series)} (${F.esc(cash.unit || '')}): $${n0(cash.latest)}B on ${F.esc(cash.date || '—')} · 1 week ${sgn0(cash.change_1w)}B · 4 weeks ${sgn0(cash.change_4w)}B · 13 weeks ${sgn0(cash.change_13w)}B · 52 weeks ${sgn0(cash.change_52w)}B (${p1(cash.change_52w_pct)}). Weekly data published monthly by the Fed's H.6 release, so the latest week can be six weeks old. Source FRED series ${F.esc(cash.series)}.`);
    } else hide('cash-card');
    // short volume
    if (shortv && (shortv.symbols || []).length) {
      g('short-card').hidden = false;
      F.table(g('short'), [{key: 'symbol', label: 'Symbol', left: true, fmt: v => `<b>${F.esc(v)}</b>`}, {key: 'date', label: 'Date', fmt: F.esc}, {key: 'short_ratio', label: 'Short ratio', fmt: v => isNum(v) ? v.toFixed(1) + '%' : '—'}, {key: 'short_ratio_avg', label: `Avg ${shortv.days ?? ''}d`, fmt: v => isNum(v) ? v.toFixed(1) + '%' : '—'}, {key: 'ratio_vs_avg', label: 'vs avg', fmt: v => isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + ' pts' : '—', cls: F.cls}, {key: 'short_volume', label: 'Short volume', fmt: n0}, {key: 'total_volume', label: 'Total volume', fmt: n0}, {key: 'days', label: 'Days', fmt: v => String(v ?? '—')}], shortv.symbols, {sortKey: 'ratio_vs_avg', keep: true});
      const th = g('short').querySelector('th[data-key="short_ratio"]'); if (th) th.innerHTML = FA.term('short volume', 'Short ratio'); F.armTerms(g('short'));
    }
    // trend chart
    const T = I && I.trend;
    if (T && (T.series || []).length) {
      const WIN = [[50], [100], [200]];
      const w200 = T.wma_200;
      const AVG = {50: {name: '50-week (momentum)', color: 'var(--muted)', width: 1.25, dash: '1 4', opacity: 0.9, endLabel: false}, 100: {name: '100-week', color: 'var(--muted)', width: 1.25, dash: '6 4', opacity: 0.9, endLabel: false}, 200: {name: '200-week', color: F.S[1], width: 3.5, endLabel: true}};
      // rows: weekly or daily {date, close, wma_*}. fit: scale the axis to the close and leave out an average
      // that sits off that scale, naming it in the note; otherwise the 200-week and its zone carry the reading.
      const drawTrend = (box, rows, {fit, daily, label}) => {
        const pts = k => rows.map(r => [Date.parse(r.date), r[k]]), xs = rows.map(r => Date.parse(r.date));
        const closes = rows.map(r => r.close).filter(isNum), lo = Math.min(...closes), hi = Math.max(...closes), span = Math.max(hi - lo, hi * 0.01);
        const onScale = n => !fit || rows.every(r => !isNum(r[`wma_${n}`]) || (r[`wma_${n}`] >= lo - span && r[`wma_${n}`] <= hi + span));
        const shown = [50, 100, 200].filter(onScale), off = [50, 100, 200].filter(n => !onScale(n)), bands = [];
        if (!fit && w200 && isNum(w200.band_low_pct) && isNum(w200.band_high_pct)) {
          const edge = pct => rows.map(r => [Date.parse(r.date), isNum(r.wma_200) ? r.wma_200 * (1 + pct / 100) : null]);
          bands.push({lo: edge(w200.band_low_pct), hi: edge(w200.band_high_pct), color: F.S[1], opacity: 0.13, legend: '200-week neutral zone (20th–80th percentile gap)'});
        }
        const avg = n => ({...AVG[n], points: pts(`wma_${n}`)});
        const close = {name: 'S&P 500', points: pts('close'), color: fit ? 'var(--ink)' : 'var(--ink2)', width: fit ? 2.5 : 1.75, endLabel: false};
        F.lines(box, {series: [...shown.filter(n => n !== 200).map(avg), close, ...shown.filter(n => n === 200).map(avg)],
          bands, xIsDate: true, xFmt: daily ? snapFmt(xs, fit ? dayFmt : fullFmt) : undefined, xTicks: daily ? tickAt(xs, box) : undefined, height: 260, width: wOf(box), yFmt: v => F.num(v, 0), logY: true, aria: `S&P 500 ${daily ? 'daily' : 'weekly'} close over ${label} with its 50-, 100- and 200-week moving averages`});
        const last = rows[rows.length - 1];
        return (daily ? `Daily closes, ${F.esc(fullFmt(Date.parse(rows[0].date)))} to ${F.esc(fullFmt(Date.parse(last.date)))}. Each day's averages count that day's close as its week's close.` : '') +
          (off.length ? ` Off this scale: ${off.map(n => `${n}-week average ${n0(last[`wma_${n}`])}`).join(' · ')}.` : ''); };
      // with indices.py --history the chart zooms from five years of weeks down to the latest week of daily closes
      const DAILY = (T.daily || []).length > 1 ? T.daily : null;
      // the weekly series is five years, or twenty with --history; a longer range shows only when the weeks exist
      const YEARS = [[5, 260], [10, 520], [20, 1040]].filter(([, n], i, a) => !i || T.series.length > a[i - 1][1]);
      const trendRanges = [...(DAILY ? RANGES.map(([label, n]) => [label, box => drawTrend(box, n ? DAILY.slice(-n) : DAILY, {fit: !!n, daily: true, label})]) : []),
        ...YEARS.map(([y, n]) => [`${y} years`, box => drawTrend(box, T.series.slice(-n), {label: `${y} years`})])];
      // opens on a year of daily closes; without them, on five years of weeks
      if (trendRanges.length > 1) ranged(g('trend-chart'), trendRanges, DAILY ? RANGES.length - 1 : 0);
      else { const tc = g('trend-chart'); if (tc._faRO) tc._faRO.disconnect(); drawTrend(tc, T.series, {label: '5 years'}); let tw = tc.clientWidth;
        tc._faRO = new ResizeObserver(() => { const w = tc.clientWidth; if (w && Math.abs(w - tw) > 4) { tw = w; drawTrend(tc, T.series, {label: '5 years'}); } }); tc._faRO.observe(tc); }
      const sg = v => isNum(v) ? (v >= 0 ? '+' : '') + v.toFixed(1) + '%' : '—';
      const rows = WIN.map(([n]) => [n, T[`wma_${n}`]]).filter(([, w]) => w);
      setHtml('trend-table', '<table><thead><tr><th class="l">Average</th><th class="l">Level</th><th>Value</th><th>Gap</th><th>' + FA.term('percentile', 'Pctl') + '</th><th>Typical</th><th>' + FA.term('time below', 'Below') + '</th></tr></thead><tbody>' +
        rows.map(([n, w]) => `<tr><td class="l">${n === 200 ? FA.term('200-week average', '200-week') : n + '-week'}</td><td class="l"><b>${F.esc(w.level)}</b></td><td>${n0(w.average)}</td><td class="${F.cls(w.gap_pct)}">${sg(w.gap_pct)}</td><td>${p0(w.percentile)}</td><td>${sg(w.median_gap_pct)}</td><td>${isNum(w.share_below_pct) ? w.share_below_pct + '%' : '—'}</td></tr>`).join('') + '</tbody></table>');
      setHtml('trend-note', `Closes as of ${F.esc(T.as_of || '—')}; the week in progress counts at its latest close. Pctl ranks the gap against every week since ${F.esc(String(T.history_from || '').slice(0, 4))}: extended at or above the 80th, depressed at or below the 20th. Below is the share of weeks the index closed under the average. A distance from trend, not a valuation.`);
    } else hide('trend-card');
    // interest rates beside the trend: FRED levels, every observation in the latest year and weekly before it
    const IR = I && I.interest_rates;
    const irs = ((IR && IR.series) || []).filter(r => r && Array.isArray(r.points) && r.points.length > 1);
    if (irs.length) {
      g('rates-card').hidden = false;
      const RCOL = {DFF: F.S[4], DGS2: F.S[5], DGS10: F.S[6], MORTGAGE30US: F.S[3]};
      const lastDay = irs.map(r => r.points[r.points.length - 1][0]).sort().pop(), end = Date.parse(lastDay);
      const back = days => new Date(end - days * 864e5).toISOString().slice(0, 10);
      const sgn = d => `${d > 0 ? '+' : d < 0 ? '−' : ''}${Math.abs(d).toFixed(2)}`;
      // each line starts at its last value on or before the range's first day, so weekly and monthly series join in
      const drawRates = (box, from, label, short) => {
        const lines = irs.map((r, i) => { let k = 0; r.points.forEach((p, j) => { if (p[0] <= from) k = j; });
          return {name: r.label, color: RCOL[r.series] || F.S[i % 8], width: 1.8, points: r.points.slice(k).map((p, j) => [j === 0 && p[0] < from ? Date.parse(from) : Date.parse(p[0]), p[1]])}; })
          .filter(l => l.points.length > 1);
        setHtml('rates-summary', lines.map(l => { const a = l.points[0][1], b = l.points[l.points.length - 1][1];
          return `${F.esc(l.name)} <b>${b.toFixed(2)}%</b> <span class="muted">(${sgn(b - a)} pts)</span>`; }).join(' · '));
        const xs = [...new Set(lines.flatMap(l => l.points.map(p => p[0])))].sort((a, b) => a - b);
        F.lines(box, {series: lines, xIsDate: true, xFmt: short ? snapFmt(xs, dayFmt) : undefined, xTicks: short ? tickAt(xs, box) : undefined, yFmt: v => v.toFixed(2) + '%', height: 380, width: wOf(box), aria: `Fed funds, Treasury and mortgage rates over ${label}`});
        return `${F.esc(fullFmt(Date.parse(from)))} to ${F.esc(fullFmt(end))}.`; };
      const RR = [['1 week', 7, 1], ['1 month', 31, 1], ['3 months', 92, 1], ['1 year', 366, 0], ['5 years', 1827, 0], ['10 years', 3653, 0], ['20 years', 7305, 0]];
      const first = irs.map(r => r.points[0][0]).sort()[0];
      const avail = RR.filter(([, d], i) => i < 4 || back(RR[i - 1][1]) >= first);
      ranged(g('rates-chart'), avail.map(([label, d, short]) => [label, box => drawRates(box, back(d), label, !!short)]), Math.max(0, avail.findIndex(([l]) => l === '1 year')));
      const miss = (IR.unavailable || []).map(u => `${F.esc(u.label)} (${F.esc(u.series)})`);
      const old = g('rates-miss'); if (old) old.remove();
      const oldEnd = g('rates-ends'); if (oldEnd) oldEnd.remove();
      // say which point is a quote and which lines stop before the chart's last day
      const ends = irs.map(r => { const d = r.points[r.points.length - 1][0];
        return r.intraday ? `${F.esc(r.label)} on ${F.esc(fullFmt(Date.parse(r.intraday.date)))} is the delayed ${F.esc(r.intraday.source)} quote; FRED posts it a day late.`
          : d < lastDay ? `${F.esc(r.label)} ends ${F.esc(fullFmt(Date.parse(d)))}.` : ''; }).filter(Boolean);
      if (ends.length) g('rates-card').insertAdjacentHTML('beforeend', `<p class="note" id="rates-ends">${ends.join(' ')}</p>`);
      if (miss.length) g('rates-card').insertAdjacentHTML('beforeend', `<p class="note" id="rates-miss">FRED did not serve ${miss.join(', ')}; ${miss.length === 1 ? 'it is' : 'they are'} left off the chart.</p>`);
    }
    // card help
    const ord = v => { if (!isNum(v)) return '—'; const n = Math.round(v), t = n % 100; return n + (t >= 11 && t <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'); };
    const help = (id, spec) => { const c = g(id); if (c && !c.hidden) F.help(c, spec); };
    const sp2 = I && I.spreads ? I.spreads['10y_13w'] : null;
    help('trend-card', {lead: 'How far the S&P 500 has run from its own trend over about one, two and four years.',
      sections: [{title: 'About the 200-week average', html: '<p>The 200-week average is the mean of the last 200 weekly closes, about four years. It is known to many investors from a line attributed to Charlie Munger: that buying high-quality stocks at their 200-week average would beat the S&P 500 by a wide margin. That line was about single stocks, not the index.</p><p>For the S&P 500 it has worked as a deep floor. Since 1950 the index has closed below it about one week in six, in long stretches during 1969–71, 1973–76, 2001–04 and 2008–10, and briefly in 1962, 1966, 1982, 2011, 2020 and 2022. The 1987 crash never closed a week below it.</p>'},
        {title: 'How to read it', html: '<p>The index drifts up, so it normally sits well above this line: the typical gap since 1950 is about +17%. The shaded zone is the middle 60% of that history. Above the zone is extended, inside it neutral, below it depressed; below the line itself is the rare case.</p><p>Since 1950, extended readings were followed by a down year about one time in three and depressed ones about one in five, with similar average returns, and the gap said almost nothing about the next five years. It shows how far price has run from its trend. It is not a valuation and not a timing signal.</p>'},
        {title: 'Reading the levels', html: '<p>The index drifts up over time, so it usually sits above these averages: the typical gap is the yardstick, not zero. Extended means the gap is in the top fifth of its history since 1950, depressed the bottom fifth.</p><p>This is not a valuation. Since 1950, extended 100- and 200-week gaps were followed by a down year somewhat more often, an extended 50-week gap less often, and none said much about the next five years.</p>'}]});
    help('rates-card', {lead: 'Four interest rates over the same kind of range as the S&P 500 chart: the Fed\u2019s policy rate, two Treasury yields and the 30-year mortgage rate.',
      sections: [{title: 'What the lines are', html: '<p>All four come from the Federal Reserve Bank of St. Louis (FRED). The fed funds rate is what banks charge each other overnight; it moves when the Fed changes policy. The 2-year Treasury yield tracks where the market expects that rate to go. The 10-year Treasury yield is the benchmark for long-term borrowing and for what bonds pay. The 30-year mortgage rate is Freddie Mac\u2019s weekly average for a fixed-rate home loan.</p>'},
        {title: 'How to read it', html: '<p>The change beside each rate is in percentage points over the range. Rising rates tend to weigh on bond prices and on stocks valued for growth far in the future; falling rates tend to help both. A 2-year yield below the fed funds rate means the market expects cuts. Over the latest year the lines use every published value; before that, the last value of each week.</p>'}]});
    help('idx-card', {lead: 'Where the main stock indexes, interest rates and a few macro prices closed, and how far they moved over the day and the week.',
      sections: [{title: 'The spread line', html: `<p>A spread is one yield minus another. The 10-year minus the 13-week Treasury yield${isNum(sp2) ? ` is ${n2(sp2)} points` : ''}: positive is the usual shape, with long loans paying more; negative (an inverted curve) has often come before recessions, with a variable lag.</p>`}]});
    const c0 = contracts[0], am0 = c0 && c0.classes && c0.classes.asset_managers;
    help('pos-card', {lead: 'How the big groups of futures traders are betting, compared with their own positions over the past year.',
      sections: [...(am0 && isNum(am0.long) && isNum(am0.short) ? [{title: `One reading: asset managers in ${c0.label}`, html: F.flow([{label: 'contracts long', value: F.num(am0.long, 0)}, {op: '−', label: 'contracts short', value: F.num(am0.short, 0)}, {op: '=', label: 'net', value: sgn0(am0.net)}]) +
          `<p>That net position sits at the ${ord(am0.percentile)} percentile of the window: 0 is the most short they have been, 100 the most long.</p>`}] : []),
        {title: 'Crowded readings', html: '<p>A percentile at or below 10, or at or above 90, is an extreme for that group. Extremes show where a lot of money already leans; they are not a forecast.</p>'},
        {title: 'What the research says', html: plainAbout}]});
    const br = I && I.breadth;
    help('sec-card', {lead: 'Which industries are leading or lagging, seen three ways: price, futures positioning and money flowing into each sector fund.',
      sections: br ? [{title: 'How broad the move is', html: `<p>${br.sectors_above_50sma ?? '—'} of ${br.sectors_total ?? '—'} sectors are above their 50-day average price. Few sectors above it means a market carried by a narrow group.</p>`}] : []});
    const f0 = etf && (etf.funds || []).find(f => isNum(f.flow_5d_usd));
    help('etf-card', {lead: 'Money moving into or out of large index funds, sized against each fund’s assets.',
      sections: [{title: 'Creations and redemptions', html: '<p>When investors put money into an ETF, new shares are created; when they take money out, shares are redeemed. Counting shares day to day shows the flow.</p>' +
        (f0 ? `<p>${F.esc(f0.ticker)} ${f0.flow_5d_usd >= 0 ? 'took in' : 'lost'} ${F.moneyC(Math.abs(f0.flow_5d_usd))} ${f0.flow_5d_from ? `between ${F.esc(fullFmt(Date.parse(f0.flow_5d_from)))} and ${F.esc(fullFmt(Date.parse(f0.as_of)))}` : 'over the last five readings'}, ${isNum(f0.flow_5d_pct_aum) ? Math.abs(f0.flow_5d_pct_aum).toFixed(2) + '%' : '—'} of the fund's size.</p>` : '') +
        '<p>A reading is one recorded day. The page records one each day it runs, so five readings can span a week or several months. The dates under the title say which.</p>'}]});
    help('cash-card', {lead: 'Money-market fund assets, a gauge of cash waiting outside stocks and bonds.',
      sections: cash && isNum(cash.latest) ? [{title: 'Latest reading', html: F.flow([{label: `a year before ${cash.date}`, value: '$' + F.num(cash.latest - (cash.change_52w || 0), 1) + 'B'}, {op: '+', label: '52-week change', value: (cash.change_52w >= 0 ? '+' : '−') + '$' + F.num(Math.abs(cash.change_52w || 0), 1) + 'B'}, {op: '=', label: 'now', value: '$' + F.num(cash.latest, 1) + 'B'}]) +
        '<p>Rising balances mean cash is building up; falling means it is being spent or invested.</p>'}] : []});
    const s0 = shortv && (shortv.symbols || [])[0];
    help('short-card', {lead: 'The share of each day’s trading that was short selling, against the symbol’s own recent average.',
      sections: s0 && isNum(s0.short_volume) && isNum(s0.total_volume) ? [{title: `${s0.symbol} on ${s0.date}`, html: F.flow([{label: 'shares sold short', value: F.num(s0.short_volume, 0)}, {op: '÷', label: 'shares traded', value: F.num(s0.total_volume, 0)}, {op: '=', label: 'short ratio', value: isNum(s0.short_ratio) ? s0.short_ratio.toFixed(1) + '%' : '—'}]) +
        '<p>Market makers sell short all day to fill orders, so a large share is normal. Compare a symbol with its own average, not with other symbols.</p>'}] : []});
    // flags and notes
    const flags = [];
    if (W) { for (const k of ['positioning', 'etf_flows', 'cash', 'short_volume']) { const b = W[k]; if (b && b.error) flags.push([b.code || 'ERROR', `${k}: ${b.error}`]); }
      if (pos && (pos.missing || []).length) flags.push(['NOT_REPORTED', `no report within the window for ${pos.missing.length} contract${pos.missing.length > 1 ? 's' : ''}: ${pos.missing.join(', ')}`]);
      if (etf && (etf.unavailable || []).length) flags.push(['NOT_IN_FINDER', `no State Street data for ${etf.unavailable.join(', ')}`]); }
    g('flags').innerHTML = flags.length ? flags.map(([c, m]) => `<li><b>${F.esc(c)}</b>${F.esc(m)}</li>`).join('') : '<li class="muted" style="border-color:var(--grid)">None</li>';
    g('notes').innerHTML = (W && W.notes || []).map(n => `<li>${F.esc(n)}</li>`).join('');
  };
  return {bind, draw};
})());
"""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"render.py: {message}")


def _num(v: object, dp: int = 2) -> str:
    return f"{v:,.{dp}f}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "—"


def _signed(v: object, dp: int = 1) -> str:
    return f"{v:+.{dp}f}%" if isinstance(v, (int, float)) and not isinstance(v, bool) else "—"


def _pct100(v: object) -> object:
    """indices.py gives vix_percentile_1y as a 0-1 fraction; the page shows it on a 0-100 scale."""
    return v * 100 if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def _find(rows: object, symbol: str) -> dict:
    return next((r for r in (rows or []) if isinstance(r, dict) and r.get("symbol") == symbol), {}) if isinstance(rows, list) else {}


def _headline(indices: dict | None, flows: dict | None) -> str:
    """Static one-line summary so the page reads without JavaScript; it sits in the noscript note."""
    parts = []
    if indices:
        spx, vix, tnx = _find(indices.get("indices"), "^GSPC"), _find(indices.get("indices"), "^VIX"), _find(indices.get("rates"), "^TNX")
        if spx:
            parts.append(f"S&P 500 {_num(spx.get('last'))} ({_signed(spx.get('day_change_pct'))})")
        trend = indices.get("trend") or {}
        w200 = trend.get("wma_200") or {}
        if isinstance(w200.get("gap_pct"), (int, float)):
            parts.append(f"vs 200-week average {_signed(w200.get('gap_pct'))} ({w200.get('level')})")
        if vix:
            parts.append(f"VIX {_num(vix.get('last'), 1)} (1y percentile {_num(_pct100(indices.get('vix_percentile_1y')), 0)})")
        if isinstance(tnx.get("last"), (int, float)):
            parts.append(f"10y {_num(tnx.get('last'))}%")
    if flows:
        pos, etf, cash = flows.get("positioning") or {}, flows.get("etf_flows") or {}, flows.get("cash") or {}
        if pos.get("report_date"):
            parts.append(f"positioning as of {pos['report_date']}")
        if etf.get("as_of"):
            parts.append(f"ETF flows as of {etf['as_of']}")
        if isinstance(cash.get("latest"), (int, float)):
            parts.append(f"retail money funds ${cash['latest']:,.0f}B ({cash.get('date') or '—'})")
    return " · ".join(parts) or "no data"


def _dates(indices: dict | None, flows: dict | None) -> str:
    """The line under the title: the date each source runs to. The figures themselves are in the tiles."""
    parts = []
    trend = (indices or {}).get("trend") or {}
    if trend.get("as_of"):
        parts.append(f"Prices to the close of {trend['as_of']}")
    pos, etf, cash = ((flows or {}).get(k) or {} for k in ("positioning", "etf_flows", "cash"))
    if pos.get("report_date"):
        parts.append(f"positioning as of {pos['report_date']}")
    if etf.get("as_of"):
        parts.append(f"ETF flows as of {etf['as_of']}")
    if cash.get("date"):
        parts.append(f"retail money funds as of {cash['date']}")
    return " · ".join(parts) or "Market flows and positioning"


def _day(v: object) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _stale_cards(indices: dict | None, flows: dict | None) -> dict[str, int]:
    """Card id -> trading sessions its data runs behind the page's prices, for cards two or more behind.
    A live page sorts these below the current cards, oldest last."""
    idx = indices or {}
    prices = _day(((idx.get("trend") or {}).get("as_of")) or idx.get("as_of"))
    if prices is None:
        return {}

    def block(key: str) -> dict:
        v = (flows or {}).get(key)
        return v if isinstance(v, dict) else {}

    shorts = [d for d in (_day(r.get("date")) for r in (block("short_volume").get("symbols") or []) if isinstance(r, dict)) if d]
    dated = {"pos-card": _day(block("positioning").get("report_date")), "etf-card": _day(block("etf_flows").get("as_of")),
             "cash-card": _day(block("cash").get("date")), "short-card": max(shorts) if shorts else None}
    behind = {card: clock.sessions_behind(d, prices) for card, d in dated.items() if d}
    return {card: n for card, n in behind.items() if n >= 2}


def _load(path: str | None, what: str) -> dict | None:
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InvalidInput(f"could not read {what} JSON: {exc}") from exc
    return data


def build(flows: dict | None, indices: dict | None, summary: dict | None = None) -> str:
    if flows is not None and not (isinstance(flows, dict) and "sources" in flows and any(k in flows for k in ("positioning", "etf_flows", "cash", "short_volume"))):
        raise InvalidInput("--in must be a flows.py result (a JSON object with sources and at least one of positioning, etf_flows, cash, short_volume)")
    if indices is not None and not (isinstance(indices, dict) and isinstance(indices.get("indices"), list)):
        raise InvalidInput("--indices must be an indices.py result (a JSON object with an indices list)")
    if flows is None and indices is None:
        raise InvalidInput("at least one of --in (a flows.py result) or --indices (an indices.py result) is required")
    body = BODY.replace("{{HEADLINE}}", html.escape(_headline(indices, flows))).replace("{{DATES}}", html.escape(_dates(indices, flows)))
    body = body.replace("{{SUMMARY}}", summary_card.card_html(summary))
    for card, n in _stale_cards(indices, flows).items():
        body = body.replace(f'id="{card}"', f'id="{card}" data-stale-sessions="{n}"', 1)
    script = SCRIPT
    if (summary or {}).get("chart"):
        body = summary_card.CHART_CSS + body
        script = SCRIPT + summary_card.CHART_JS + CHART_SCRIPT
    return page.render(TITLE, {"flows": flows, "indices": indices}, summary_card.with_card_notes(body, summary), script)


def _count_flags(flows: dict | None) -> int:
    if not flows:
        return 0
    n = sum(1 for k in ("positioning", "etf_flows", "cash", "short_volume") if isinstance(flows.get(k), dict) and flows[k].get("error"))
    pos, etf = flows.get("positioning") or {}, flows.get("etf_flows") or {}
    return n + (1 if pos.get("missing") else 0) + (1 if etf.get("unavailable") else 0)


def main(argv: list[str] | None = None) -> int:
    def go(args: list[str]) -> dict:
        p = _Parser(prog="render.py", add_help=False)
        p.add_argument("--in", dest="inp", default=None)
        p.add_argument("--indices", default=None)
        p.add_argument("--out", required=True)
        p.add_argument("--summary", default=None)
        ns = p.parse_args(args)
        flows, indices = _load(ns.inp, "flows"), _load(ns.indices, "indices")
        summary = summary_card.load(ns.summary, TARGETS, CHARTS) if ns.summary else None
        dropped = bool(summary and "for_you" in summary and not summary_card.full_read_today())
        if dropped:
            del summary["for_you"]
        out = page.write(ns.out, build(flows, indices, summary))
        pos = (flows or {}).get("positioning") or {}
        etf = (flows or {}).get("etf_flows") or {}
        result = {"out": str(out), "title": TITLE, "indices": len((indices or {}).get("indices") or []), "contracts": len(pos.get("contracts") or []), "funds": len(etf.get("funds") or []), "flags": _count_flags(flows)}
        if dropped:
            result["for_you_dropped"] = "no full portfolio read today"
        return result

    return output.run(go, argv)


if __name__ == "__main__":
    sys.exit(main())

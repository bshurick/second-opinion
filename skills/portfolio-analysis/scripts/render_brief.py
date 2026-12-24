#!/usr/bin/env python3
"""Usage: render_brief.py [--in snapshot.json] --out page.html [--summary summary.json] [--history history.json]

Turns one ``snapshot.py`` result (a file, or stdin when ``--in`` is omitted) into a self-contained
interactive HTML page for the Artifact tool: a Headlines card with a collapsed Coverage table when the
input came from ``brief.py``, stat tiles for the totals, accounts as bars, an allocation
donut (bonds, US equities, international equities, cash, other) with the bucket bars, sector exposure
looked through ETF/mutual-fund holdings with today's move and the gain vs cost of the stocks held in each sector (falling back to single stocks only for an older snapshot
without ``sector_exposure``), a sortable holdings table with an account filter and search, movers,
upcoming events and the change since the last saved snapshot when present, dated headlines under each mover
(``news``), a per-holding detail panel (click a row: what it is from ``profiles``, a one-year price chart from
``price_history``, links to the quote page, SEC filings and the company site), a one-line intro with a
"How to read this page" walkthrough, glossary terms, and the flags. Prints
``{"out": path, "title": ..., "positions": n, "flags": n, "headlines": n}``. Exit 2 on a missing or malformed input.

The page is a fragment (no html/head/body tags): the Artifact host wraps it. Every number shown comes
from the snapshot JSON; the page formats, sorts and filters, it never recomputes totals. The one exception
is ``--summary``: the headline analysis card at the top is text the model wrote, which ``summary_card``
holds to its rules. A summary that breaks one is exit 2 and no page is written. Without the flag there is no card.

``--history`` takes a ``history_report.py`` result and adds a "Performance vs. the market" card beside Headlines,
in the first screen, with Accounts beside Upcoming events below them: the portfolio's time-weighted return against the S&P 500, Nasdaq and Dow, an account picker, and range
buttons (1M, 3M, YTD, 1Y, All) that rebase every line to 0% at the start of the range. The history's flags join
the Flags section. Without the flag the page is byte-for-byte what it was before the card existed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))

from second_opinion import output, page, summary_card  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

TITLE = "Portfolio Snapshot"

# The sections a headline analysis link may point to.
TARGETS = (
    "headlines-card", "accounts-card", "alloc-card", "sector-card", "movers-card",
    "holdings-card", "events-card", "compare-card", "perf-card", "flags-section",
)

BODY = """
<style>#holdings td.l{white-space:normal;min-width:120px}#hold-more,#ev-more{margin-top:10px}.grid2>section{margin-bottom:0}#accounts{display:grid;grid-template-columns:minmax(0,180px) minmax(0,1fr) auto;gap:14px 12px;align-items:center;align-content:start}.acct-row{display:contents}#accounts>.note{grid-column:1/-1;margin:0}.acct-row .nm{display:block;color:var(--ink);font-weight:500}.acct-row .acct-sub{display:block;font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}.acct-track{position:relative;height:14px}.acct-axis{position:absolute;top:-4px;bottom:-4px;width:1px;background:var(--ring)}.acct-bar{position:absolute;top:0;height:14px}.acct-bar.up{border-radius:0 4px 4px 0}.acct-bar.down{border-radius:4px 0 0 4px}.acct-row .val{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--ink)}.acct-row .est{color:var(--muted)}@media (max-width:600px){#accounts{grid-template-columns:minmax(0,1fr) minmax(48px,25%) auto;gap:12px 8px}}#sectors.sec-perf{display:grid;grid-template-columns:max-content minmax(70px,1fr) auto auto auto;gap:7px 12px;align-items:center;font-size:13px}.sec-row{display:contents}.sec-row>*{white-space:nowrap}.sec-row .n{text-align:right;font-variant-numeric:tabular-nums}.sec-head>*{font-size:11.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}.sec-row.funds>span:first-child{color:var(--muted)}#sectors .track{display:flex;height:12px;background:var(--grid);border-radius:3px;overflow:hidden}#sectors .fill{height:100%;background:var(--s1)}#sectors .fill.via{opacity:.4}.sec-key{grid-column:1/-1;display:flex;gap:14px;font-size:12px;color:var(--muted)}.sec-key i{display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--s1);margin-right:5px;vertical-align:-1px}.sec-key i.via{opacity:.4}</style>
<h1>Portfolio Snapshot</h1>
<p class="sub" id="asof"></p>
<div id="explain"></div>
<div class="tiles" id="tiles"></div>
{{SUMMARY}}
<div class="grid2">
<section class="card" id="headlines-card" data-edge="news" data-static hidden><h2>Headlines</h2>
  <p class="sub hl-totals" id="hl-totals"></p>
  <ul class="hl" id="headlines"></ul>
  <button type="button" class="chip" id="hl-more" hidden></button>
  <details class="cov"><summary id="cov-line"></summary><div class="twrap" id="coverage"></div></details></section>
  <div class="card" id="accounts-card" data-live-card><h2>Accounts</h2><p class="sub">How each account moved today, with its value and share of the total.</p><div id="accounts"></div></div>
</div>
<section class="card" id="movers-card" data-live-card data-wide data-static="News"><h2>Movers today</h2><p class="sub">The holdings that moved your total most today, in dollars, with the newest dated story for each stock.</p><div id="movers"></div></section>
<section class="card" id="events-card" data-static hidden><h2>Upcoming events</h2><p class="sub">Earnings and dividend dates for what you hold, and your next loan and card payments.</p><div class="twrap" id="events"></div><button type="button" class="chip" id="ev-more" hidden></button></section>
<div class="grid2">
  <div class="card" id="alloc-card" data-live-card><h2>Allocation</h2><p class="sub">How the money splits between US stocks, international stocks, bonds, cash and other.</p><div style="display:flex;gap:18px;flex-wrap:wrap;align-items:flex-start">
    <div id="donut"></div><div style="flex:1;min-width:180px"><div id="buckets"></div></div></div>
    <p class="note" id="alloc-note"></p><p class="note" id="conc"></p></div>
  <div class="card" id="sector-card" data-live-card><h2>Sectors</h2><p class="sub" id="sector-sub"></p><div id="sectors"></div></div>
</div>
<section class="card" id="holdings-card" data-live-card data-wide><h2>Holdings</h2>
  <p class="sub">Click a row for what the holding is, its one-year price history and where it sits across accounts.</p>
  <div class="controls">
    <input id="q" type="search" placeholder="Search symbol or name" aria-label="Search holdings">
    <select id="acct" aria-label="Filter by account"><option value="">All accounts</option></select>
    <span class="muted" id="count"></span>
  </div>
  <div class="twrap" id="holdings"></div>
  <button type="button" class="chip" id="hold-more" hidden></button>
</section>
<section class="card" id="compare-card" data-static hidden><h2>Change since last snapshot</h2><p class="sub" id="compare-line"></p><div class="twrap" id="compare"></div></section>
<section data-help="none" id="flags-section" data-static><h2>Flags</h2>""" + page.FLAGS_INTRO + """<ul class="flags" id="flags"></ul></section>
<p class="note">Headlines are the newest dated stories Yahoo lists for each mover in the last 7 days; the dateline is the publication date, and a story is context, not the cause of the move. Quotes are delayed. Weights are of total value across every connected account. Unrealized P&amp;L excludes positions with no cost basis. General information, not financial advice.</p>
"""

# Charts the summary card can name in its optional "chart" field, drawn beside its text. Each one
# shows figures already in the snapshot (or, for vs_market, the history); none forecasts anything.
CHARTS = ("day_split", "top_movers", "vs_market", "mix")

CHART_SCRIPT = r"""
PAGE.add({draw() {
  const D = window.DATA, F = FA, T = D.totals || {}, P = D.positions || [], H = D.history || {};
  const num = SC.num, rows = SC.rows, pctFmt = v => F.pct(v, 2, true);
  const charts = {
    day_split: () => {
      const S = (D.concentration || {}).single_stock || {};
      if (!num(S.day_change) || !num(T.day_change)) return null;
      const rest = T.day_change - S.day_change;
      return {title: 'Where today’s move came from', html: rows([
        {label: 'Stocks', v: S.day_change, tip: `${S.count} single stocks`},
        {label: 'Funds', v: rest, from: S.day_change, tip: 'funds and everything else that moved'},
        {sep: 1},
        {label: 'Net', v: T.day_change, net: 1, color: 'var(--s1)'},
      ]), note: `Your ${S.count} single stocks against your funds and everything else. Cash does not move.`};
    },
    top_movers: () => {
      const m = P.filter(p => num(p.day_change) && p.day_change !== 0).sort((a, b) => b.day_change - a.day_change);
      if (!m.length) return null;
      const top = m.slice(0, 4), bot = m.slice(-4).filter(p => !top.includes(p));
      return {title: 'Biggest dollar moves today', html: rows([...top, ...bot].map(p => ({label: p.symbol, v: p.day_change, tip: `${p.name || p.symbol} ${F.pct(p.day_change_pct, 2, true)}`}))),
        note: 'The four largest dollar gains and losses, from largest gain to largest loss.'};
    },
    vs_market: () => {
      const it = num(T.day_change_pct) ? [{label: 'You', v: T.day_change_pct, color: 'var(--s1)', net: 1}] : [];
      let day = '';
      (H.benchmarks || []).forEach(b => { const p = b.points || []; if (p.length > 1) { day = p[p.length - 1][0]; it.push({label: b.symbol || b.label, v: p[p.length - 1][1] / p[p.length - 2][1] - 1, color: 'var(--muted)', tip: b.label}); } });
      if (it.length < 2) return null;
      return {title: 'Your day against the market', html: rows(it, pctFmt), note: `SPY, QQQ and DIA track the S&P 500, Nasdaq and Dow; their close on ${day} against the one before.`};
    },
    mix: () => {
      const B = (D.allocation || {}).buckets || {};
      const order = [['cash', 'Cash', 'var(--s4)'], ['us_equity', 'US stocks', 'var(--s1)'], ['bonds', 'Bonds', 'var(--s3)'], ['intl_equity', 'International', 'var(--s7)'], ['other', 'Other', 'var(--s5)']].filter(([k]) => (B[k] || {}).value > 0);
      if (!order.length) return null;
      return {title: 'Where the money sits', html: '<div class="sc-stack">' + order.map(([k, n, c]) => `<span style="width:${B[k].weight * 100}%;background:${c}" title="${n}"></span>`).join('') + '</div>' +
        '<div class="sc-key">' + order.map(([k, n, c]) => `<i style="background:${c}"></i><span>${n}</span><span class="val">${F.pct(B[k].weight)} · ${F.money(B[k].value)}</span>`).join('') + '</div>',
        note: 'Share of total value across every connected account.'};
    },
  };
  SC.mount(charts);
}});
"""

PERF_CARD = """<style>#perf-ranges .chip:disabled{opacity:.4;cursor:not-allowed;border-style:dashed}.pair #events td:last-child{white-space:normal}</style>
<section class="card" id="perf-card" data-static><h2>Performance vs. the market</h2>
  <p class="sub" id="perf-sub"></p>
  <div class="controls" id="perf-controls">
    <select id="perf-account" aria-label="Account"></select>
    <span id="perf-ranges" role="group" aria-label="Range"></span>
  </div>
  <p class="hl-totals" id="perf-summary"></p>
  <div id="perf-chart"></div>
  <p class="note" id="perf-note"></p></section>"""

SCRIPT = r"""
PAGE.add((() => {
  const F = FA;
  const g = id => document.getElementById(id);
  const HL_TOP = 3;
  const HOLD_TOP = 10, EV_TOP = 8;  // the ten largest holdings and the next eight events by date; the rest behind View all
  // the reader's choices, kept across redraws: open and expanded headlines, all holdings, all events
  let hlExpanded = false, holdAll = false, evAll = false, tbl = null;
  const hlOpen = new Set();
  const drawHeadlines = () => {
    const D = window.DATA, HL = D.headlines || [], moreBtn = g('hl-more');
    const tot = (sev, n, singular, plural) => `<span class="tot sev-${sev}"><span class="dot"></span>${n} ${n === 1 ? singular : plural}</span>`;
    const nAlert = HL.filter(h => h.severity === 'alert').length, nNotice = HL.filter(h => h.severity === 'notice').length, nInfo = HL.filter(h => h.severity === 'info').length;
    const nNew = HL.filter(h => h.status === 'new').length;
    const newTxt = nNew === 0 ? 'none new since the last brief' : `${nNew} new since the last brief`;
    g('hl-totals').innerHTML = HL.length
      ? `${tot('alert', nAlert, 'alert', 'alerts')}${tot('notice', nNotice, 'notice', 'notices')}${tot('info', nInfo, 'info', 'info')} · ${newTxt}`
      : 'No headlines from the other skills today.';
    const label = h => `<span class="pill pill-skill">${F.esc(h.skill)}</span>`;
    const newPill = h => h.status === 'new' ? '<span class="pill pill-new pill-lead">new</span>' : '';
    const hlLink = h => {
      if (!h.url || h.url.indexOf('https://') !== 0) return '';
      let host = 'link';
      try { host = new URL(h.url).hostname.replace(/^www\./, ''); } catch (e) {}
      return `<a class="hl-link" href="${F.esc(h.url)}" target="_blank" rel="noopener">${F.esc(host)}</a>`;
    };
    g('headlines').innerHTML = HL.map((h, i) => {
      const hasMore = !!(h.why || h.answer || h.detail || h.ask), open = hasMore && hlOpen.has(i);
      const showDetail = h.detail && h.detail !== h.answer;
      const more = hasMore ? `${open ? '<div class="more">' : '<div class="more" hidden>'}${h.why ? `<div class="why">${F.esc(h.why)}</div>` : ''}${h.answer ? `<div class="answer">${F.esc(h.answer)}</div>` : ''}${showDetail ? `<div class="d">${F.esc(h.detail)}</div>` : ''}${(!h.answer && h.ask) ? `<div class="d muted">Ask: ${F.esc(h.ask)}</div>` : ''}</div>` : '';
      return `<li class="sev-${F.esc(h.severity)}${hasMore ? ' toggle' : ''}${open ? ' open' : ''}" data-i="${i}"${hasMore ? ' tabindex="0"' : ''}${i >= HL_TOP && !hlExpanded ? ' hidden' : ''}><span class="dot" title="${F.esc(h.severity)}"></span><div class="body"><div class="t">${newPill(h)}${F.esc(h.title)}${label(h)}${hlLink(h)}</div>${more}</div></li>`;
    }).join('');
    if (HL.length > HL_TOP) { moreBtn.hidden = false; moreBtn.textContent = hlExpanded ? `Show top ${HL_TOP}` : `Show all ${HL.length} headlines`; }
  };
  const toggleHeadline = li => { const i = +li.dataset.i; li.classList.toggle('open'); const more = li.querySelector('.more'); if (more) more.hidden = !more.hidden;
    if (li.classList.contains('open')) hlOpen.add(i); else hlOpen.delete(i); };
  const drawEvents = () => { const ev = window.DATA.events, b = g('ev-more');
    g('events').querySelectorAll('tbody tr').forEach((tr, i) => { if (i >= EV_TOP) tr.hidden = !evAll; });
    if (Array.isArray(ev) && ev.length > EV_TOP) { b.hidden = false; b.textContent = evAll ? `Show next ${EV_TOP}` : `View all ${ev.length} events`; } };
  const bind = () => {
    const D = window.DATA;
    // the walkthrough highlights each part in turn; the tour runs its steps in page order, whatever the arrangement
    FA.explain(g('explain'), '<p>Everything you hold across your connected accounts, priced at the latest quotes.</p>', false, [
      {target: '#tiles', title: 'The totals', html: `<p>Total value, cash, today's change and ${F.term('unrealized p&l', 'unrealized P&L')} across every account. Unrealized P&L is paper gain or loss against what you paid.</p>`},
      {target: '#summary-card', title: 'The analysis', html: '<p>Written when the brief ran: what stands out today and what to look into. Its links jump to the card they name, and "What this means for you" opens under it.</p>'},
      {target: '#headlines-card', title: 'Headlines', html: `<p>One-line ${F.term('headline', 'headlines')} from the other skills, new ones first. Click one for its answer and why it matters. ${F.term('coverage', 'Coverage')} at the bottom shows which skills took part.</p>`},
      {target: '#movers-card', title: 'Movers today', html: "<p>The holdings that moved your total most today, in dollars. A stock's newest dated story sits under it as context, not as the cause.</p>"},
      {target: '#alloc-card', title: 'Where the money sits', html: `<p>${F.term('allocation', 'Allocation')} splits the money into US and international stocks, ${F.term('bonds')}, cash and other. The sector card beside it uses ${F.term('look-through')} to count each fund's holdings in their own ${F.term('sector', 'sectors')}.</p>`},
      {target: '#holdings-card', title: 'Holdings', html: '<p>Every position. Sort by any column, filter by account or search. Click a row for what the holding is and a year of prices.</p>'},
      {target: '#perf-card', title: 'Performance', html: '<p>Your return over time against SPY, QQQ and DIA over the same dates. The buttons change the range.</p>'},
      {target: '.card-help', title: 'Explain any card', html: '<p>The ⓘ beside a card\'s title explains the card and its terms. A word with a dotted underline shows its definition when you hover it.</p>'},
      {target: '#flags-section', title: 'Flags', html: '<p>Notes about the data: where a figure rests on an estimate, a default or missing data. They describe the numbers, not the investment.</p>'},
    ]);
    // a headline opens on click or Enter; its source link opens the story instead
    g('headlines').addEventListener('click', e => { if (e.target.closest('a.hl-link')) { e.stopPropagation(); return; } const li = e.target.closest('li.toggle'); if (li) toggleHeadline(li); });
    g('headlines').addEventListener('keydown', e => { const li = e.target.closest('li.toggle'); if (li && e.key === 'Enter' && !e.target.closest('a')) toggleHeadline(li); });
    g('hl-more').addEventListener('click', () => { hlExpanded = !hlExpanded;
      if (!hlExpanded) [...hlOpen].forEach(i => { if (i >= HL_TOP) hlOpen.delete(i); });
      drawHeadlines(); });
    g('hold-more').addEventListener('click', () => { holdAll = !holdAll; if (tbl) tbl.redraw(); });
    const sel = g('acct'); (D.accounts || []).forEach(a => { const o = document.createElement('option'); o.value = a.account_id; o.textContent = a.name || a.account_id; sel.appendChild(o); });
    sel.addEventListener('change', () => { if (tbl) tbl.setFilter(r => !sel.value || (r.accounts || []).includes(sel.value)); });
    g('q').addEventListener('input', e => { if (tbl) tbl.setQuery(e.target.value); });
    g('ev-more').addEventListener('click', () => { evAll = !evAll; drawEvents(); });
  };
  const draw = () => {
    const D = window.DATA, T = D.totals || {};
    const when = D.as_of ? new Date(D.as_of).toLocaleString('en-US', {dateStyle: 'medium', timeStyle: 'short'}) : '';
    const src = D.sources || {};
    // a live page's prices move on, so the line names when the brief read the accounts; the status bar carries the price time
    g('asof').textContent = 'live' in document.documentElement.dataset ? `Read at ${when} · holdings ${src.holdings || '—'} · quotes ${src.quotes || '—'}`
      : `As of ${when} · holdings ${src.holdings || '—'} · quotes ${src.quotes || '—'}` + (src.quotes === 'etrade' ? ' (real-time)' : ' (delayed)');
    // tiles
    const cashLikeVal = F.isNum(T.cash_like) ? T.cash_like : T.cash;
    const cashFloor = F.isNum(T.cash) ? Math.max(T.cash, 0) : 0;
    const mmVal = F.isNum(T.cash_like) ? T.cash_like - cashFloor : 0;
    const cashPct = F.isNum(T.cash_like_pct) ? T.cash_like_pct : T.cash_pct;
    const cashParts = [`${F.pct(cashPct)} of total`, `settled ${F.money(T.cash)}`];
    if (mmVal) cashParts.push(`money-market funds ${F.money(mmVal)}`);
    const cashSub = cashParts.join(' · ');
    const tiles = [
      ['Total value', `<span data-live="portfolio" data-field="total">${F.money(T.total_value)}</span>`, `${(D.accounts || []).length} accounts`],
      [F.term('money market fund', 'Cash'), F.money(cashLikeVal), cashSub],
      ['Day change', `<span class="${F.cls(T.day_change)}" data-live="portfolio" data-field="day_change">${F.moneyS(T.day_change)}</span>`, `${F.pct(T.day_change_pct, 2, true)} · covers ${F.pct(T.day_change_coverage)} of holdings`],
      [F.term('unrealized p&l', 'Unrealized P&L'), `<span class="${F.cls(T.unrealized_pnl)}" data-live="portfolio" data-field="unrealized">${F.moneyS(T.unrealized_pnl)}</span>`, F.isNum(T.no_cost_basis_pct) && T.no_cost_basis_pct > 0 ? `excludes ${F.pct(T.no_cost_basis_pct)} with no cost basis` : ''],
    ];
    g('tiles').innerHTML = tiles.map(([k, v, d]) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`).join('');
    // headlines + coverage
    if (Array.isArray(D.headlines)) {
      const HL = D.headlines, CV = D.coverage || [];
      if (HL.length || CV.length) {
        g('headlines-card').hidden = false;
        drawHeadlines();
        const ok = CV.filter(c => c.status === 'ok').length, sk = CV.filter(c => c.status === 'skipped').length, fl = CV.filter(c => c.status === 'failed').length;
        g('cov-line').textContent = `${ok} of ${CV.length} sources checked in ${F.isNum(D.brief_seconds) ? D.brief_seconds : '—'}s · ${sk} skipped · ${fl} failed`;
        g('coverage').innerHTML = '<table><thead><tr><th class="l">Skill</th><th class="l">Status</th><th class="l">Reason</th><th class="l">Setup</th><th>Seconds</th><th>Headlines</th></tr></thead><tbody>' +
          CV.map(c => `<tr><td class="l">${F.esc(c.skill)}</td><td class="l ${F.esc(c.status)}">${F.esc(c.status)}</td><td class="l">${F.esc(c.reason || '')}</td><td class="l">${F.esc(c.hint || '')}</td><td>${F.isNum(c.seconds) ? c.seconds.toFixed(1) : '—'}</td><td>${c.headlines ?? 0}</td></tr>`).join('') + '</tbody></table>';
      }
    }
    // accounts
    const accts = D.accounts || [];
    // the day's move as diverging bars on one zero axis: green right, red left; value and share sit
    // under the name. '—' and no bar when an older snapshot or an unquoted account has no day figure,
    // est. when part of it comes from a proxy ETF. An account worth under $1 that did not move is left out.
    const visA = accts.filter(a => Math.abs(a.total_value || 0) >= 1 || (F.isNum(a.day_change) && a.day_change !== 0));
    const hidA = accts.length - visA.length;
    const movesA = visA.map(a => F.isNum(a.day_change) ? a.day_change : 0);
    const loA = Math.min(0, ...movesA), hiA = Math.max(0, ...movesA), spanA = (hiA - loA) || 1, xA = v => (v - loA) / spanA * 100;
    g('accounts').innerHTML = visA.map(a => {
      const d = a.day_change, has = F.isNum(d);
      const bar = has && d !== 0 ? `<span class="acct-bar ${d > 0 ? 'up' : 'down'}" style="left:${Math.min(xA(0), xA(d))}%;width:${Math.max(Math.abs(xA(d) - xA(0)), 0.8)}%;background:${d > 0 ? 'var(--up)' : 'var(--down)'}"></span>` : '';
      const val = has ? `${F.moneyS(d)} · ${F.pct(a.day_change_pct, 2, true)}${a.day_change_estimated ? ' <span class="est">est.</span>' : ''}` : '—';
      return `<div class="acct-row"><div><span class="nm">${F.esc(a.name || a.account_id)}</span><span class="acct-sub"><span data-live="acct:${F.esc(a.account_id)}" data-field="total">${F.money(a.total_value, 0)}</span> · ${F.pct(a.weight)}</span></div>` +
        `<div class="acct-track"><span class="acct-axis" style="left:${xA(0)}%"></span>${bar}</div><div class="val">${val}</div></div>`;
    }).join('') + (hidA ? `<p class="note">${hidA} empty account${hidA === 1 ? '' : 's'} not shown</p>` : '');
    g('accounts').querySelectorAll('.acct-row').forEach((row, i) => { const a = visA[i];
      F.bindTip(row, `<b>${F.esc(a.name)}</b> ${F.esc(a.institution_name || '')}<br>${F.esc(a.account_type || '')}${a.supports_trading ? ' · trading' : ' · read-only'}<br>cash ${F.money(a.cash)} · ${a.position_count ?? '—'} positions${F.isNum(a.cash_adjusted_for_money_market) && a.cash_adjusted_for_money_market > 0 ? ` · ${F.money(a.cash_adjusted_for_money_market)} held as a money-market fund` : ''}`); });
    // allocation: bonds / US equity / international equity / cash / other
    const AL = D.allocation, B = AL ? AL.buckets : null;
    const bucketLabel = {us_equity: 'US equities', intl_equity: 'International equities', bonds: 'Bonds', cash: 'Cash', other: 'Other'};
    const bucketColor = {us_equity: F.S[0], intl_equity: F.S[2], bonds: F.S[1], cash: F.S[3], other: F.S[4]};
    if (B) {
      const parts = Object.entries(B).filter(([, v]) => v.value > 0).map(([k, v]) => ({label: bucketLabel[k] || k, value: v.value, color: bucketColor[k]}));
      F.donut(g('donut'), parts, 'allocation');
      F.bars(g('buckets'), Object.entries(B).map(([k, v]) => ({label: bucketLabel[k] || k, share: v.weight, color: bucketColor[k], text: F.money(v.value, 0) + ' · ' + F.pct(v.weight),
        tip: `<b>${bucketLabel[k] || k}</b> ${v.count} holdings<br>${F.esc((v.symbols || []).join(', ') || '—')}`})));
      g('alloc-note').textContent = (AL.note || '') + (AL.unclassified && AL.unclassified.length ? ` Not classified (in Other): ${AL.unclassified.join(', ')}.` : '');
    } else {
      const AC = D.asset_classes || {}; const classColor = {fund: F.S[0], stock: F.S[1], other: F.S[2]};
      const parts = Object.entries(AC).map(([k, v]) => ({label: k, value: v.value, color: classColor[k] || F.S[4]}));
      if (parts.length) F.donut(g('donut'), parts, 'asset class'); else g('donut').innerHTML = '<span class="muted">no allocation data</span>';
      g('alloc-note').textContent = 'Asset buckets need fund categories; showing quote types only.';
    }
    // sectors: exposure looks through ETF/mutual-fund holdings when sector_exposure is present;
    // today and vs cost are the stocks held directly in each sector, with funds as one row of their own
    const SE = D.sector_exposure;
    if (SE && SE.sectors) {
      const entries = Object.entries(SE.sectors).sort((a, b) => b[1].weight - a[1].weight);
      const NS = SE.not_sectorized || {};
      const missing = SE.missing_data || [];
      const looked = SE.looked_through || [];
      const proxied = looked.filter(s => s.indexOf(' (via ') !== -1).length;
      let sub = `Exposure looks through ${looked.length} funds` + (proxied > 0 ? ` (${proxied} via proxy)` : '') + ` (${F.pct(SE.equity_share)} of the portfolio sectorized) · ${F.pct(NS.bonds_and_cash)} bonds and cash, not sectorized`;
      if (missing.length) sub += `, no data for ${missing.join(', ')}`;
      sub += '. Today and vs cost are the stocks you own in each sector; funds move as one row. Hover a row for the holdings.';
      g('sector-sub').textContent = sub;
      const box = g('sectors'); box.innerHTML = ''; box.classList.add('sec-perf');
      const mv = (v, p) => F.isNum(v) ? `<span class="${F.cls(v)}">${F.moneyS(v, 0)}${F.isNum(p) ? ' (' + F.pct(p, 1, true) + ')' : ''}</span>` : '—';
      const pc = (v, d) => F.isNum(v) ? `<span class="${F.cls(v)}">${F.pct(v, d, true)}</span>` : '—';
      const holdTip = (title, P, extra) => `<b>${F.esc(title)}</b>` + ((P && P.holdings && P.holdings.length)
        ? `<br>${F.money(P.market_value, 0)} held · today ${mv(P.day_change, P.day_change_pct)} · vs cost ${mv(P.unrealized_pnl, P.unrealized_pnl_pct)}` +
          P.holdings.map(h => `<br><b>${F.esc(h.symbol)}</b> ${F.money(h.market_value, 0)} · today ${mv(h.day_change, h.day_change_pct)} · vs cost ${mv(h.unrealized_pnl, h.unrealized_pnl_pct)}`).join('')
        : '<br>no stocks held directly') + (extra || '');
      const addRow = (cells, cls, tipHtml) => {
        const row = document.createElement('div'); row.className = 'sec-row' + (cls ? ' ' + cls : '');
        row.innerHTML = cells.map((c, k) => k === 1 ? c : `<span class="${k > 1 ? 'n' : ''}">${c}</span>`).join('');
        if (tipHtml) [...row.children].forEach(c => F.bindTip(c, tipHtml));
        box.appendChild(row);
      };
      box.insertAdjacentHTML('beforeend', '<div class="sec-key"><span><i></i>stocks you own</span><span><i class="via"></i>inside your funds</span></div>');
      addRow(['Sector', '<span>Exposure</span>', 'Weight', 'Today', 'Vs cost'], 'sec-head');
      const maxW = Math.max(...entries.map(([, v]) => v.weight), 1e-9);
      entries.forEach(([k, v]) => {
        const P = v.performance;
        const via = (v.funds || []).length ? `<br><span class="muted">via funds: ${F.esc(v.funds.map(f => `${f.symbol} ${F.pct(f.weight)}`).join(', '))}</span>` : '';
        // one bar per sector: the solid part is stocks you own, the lighter part what your funds hold
        addRow([F.esc(k), `<div class="track" aria-label="${F.esc(k)} ${F.pct(v.weight)}: ${F.pct(v.direct)} stocks you own, ${F.pct(v.via_funds)} inside your funds"><div class="fill" style="width:${100 * v.direct / maxW}%"></div><div class="fill via" style="width:${100 * v.via_funds / maxW}%"></div></div>`,
          F.pct(v.weight), pc(P && P.day_change_pct, 2), pc(P && P.unrealized_pnl_pct, 1)], '',
          holdTip(k, P, `<br><span class="muted">exposure ${F.pct(v.weight)}: ${F.pct(v.direct)} stocks you own, ${F.pct(v.via_funds)} inside your funds</span>` + via));
      });
      const FO = SE.funds_and_other_performance;
      if (FO && FO.holdings && FO.holdings.length) addRow(['Funds and other', '<span></span>', F.pct(FO.weight), pc(FO.day_change_pct, 2), pc(FO.unrealized_pnl_pct, 1)], 'funds',
        holdTip('Funds and other', FO, '<br><span class="muted">funds span sectors, so their moves are not split by sector</span>'));
    } else {
      const SW = D.sector_weights || {};
      const stockSyms = new Set((D.positions || []).filter(p => p.sector && p.sector !== 'ETF' && p.sector !== 'Unknown').map(p => p.symbol));
      const sec = Object.entries(SW).filter(([k]) => k !== 'ETF' && k !== 'Unknown').sort((a, b) => b[1] - a[1]);
      const secTotal = sec.reduce((a, [, v]) => a + v, 0);
      g('sector-sub').textContent = sec.length ? `Single stocks only (${stockSyms.size} names, ${F.pct(secTotal)} of market value); funds are not looked through.` : 'No single-stock sector data.';
      F.bars(g('sectors'), sec.map(([k, v]) => ({label: k, share: v, color: 'var(--s1)', text: F.pct(v) + ' of value',
        tip: `<b>${F.esc(k)}</b> ${F.esc((D.positions || []).filter(p => p.sector === k).map(p => p.symbol).join(', '))}`})));
    }
    const C = D.concentration || {}, SS = C.single_stock, LP = C.largest_position;
    let conc = `${F.term('concentration', 'Concentration')} of positions: ${F.term('hhi', 'HHI')} ${F.isNum(C.hhi) ? C.hhi.toFixed(4) : '—'} (${F.esc(C.hhi_interpretation || '—')}) · top-5 ${F.pct(C.top_5_concentration)} · ${C.position_count ?? '—'} positions`;
    if (LP) conc += ` · largest ${F.esc(LP.symbol)} ${F.pct(LP.weight)}${LP.asset_class ? ' (' + F.esc(LP.asset_class) + ')' : ''}`;
    if (SS) conc += `. Single stocks: ${F.pct(SS.weight)} of value in ${SS.count} names, HHI ${SS.hhi.toFixed(4)} (${F.esc(SS.hhi_interpretation)})` + (SS.largest ? `, largest ${F.esc(SS.largest.symbol)} ${F.pct(SS.largest.weight)}` : '') + '.';
    g('conc').innerHTML = conc; F.armTerms(g('conc'));
    // holdings
    const acctName = Object.fromEntries(accts.map(a => [a.account_id, a.name]));
    const rows = (D.positions || []).map(p => ({...p, accounts_txt: (p.accounts || []).map(id => acctName[id] || id).join(', ')}));
    // a live cell: the live layer animates it when a tick changes its text
    const live = (r, field, text) => `<span data-live="${F.esc(r.symbol)}" data-field="${field}">${text}</span>`;
    const cols = [
      {key: 'symbol', label: 'Symbol', left: true, fmt: (v, r) => `<b>${F.esc(v)}</b>${r.name && r.name !== v ? `<span class="muted"> ${F.esc(r.name)}</span>` : ''}`},
      {key: 'accounts_txt', label: 'Account', left: true, fmt: v => F.esc(v)},
      {key: 'units', label: 'Units', fmt: v => F.num(v, 3)},
      {key: 'price', label: 'Price', fmt: (v, r) => live(r, 'price', F.money(v))},
      {key: 'market_value', label: 'Total', fmt: (v, r) => live(r, 'value', F.money(v))},
      {key: 'weight', label: 'Weight', fmt: v => F.pct(v)},
      {key: 'unrealized_pnl', label: 'Unrealized', fmt: v => F.moneyS(v), cls: F.cls},
      {key: 'day_change_pct', label: 'Day', fmt: (v, r) => live(r, 'day', F.pct(v, 2, true)) + (r.day_change_proxy ? ` <span class="muted" title="This fund has no public quote, or has not posted the day\u2019s price yet">est. via ${F.esc(r.day_change_proxy)}</span>` : ''), cls: F.cls},
      {key: 'week_change_pct', label: '1w', fmt: v => F.pct(v, 1, true), cls: F.cls},
      {key: 'month_change_pct', label: '1m', fmt: v => F.pct(v, 1, true), cls: F.cls},
      {key: 'sector', label: 'Sector', left: true, fmt: v => F.esc(v || '—')},
    ];
    const PH = D.price_history || {}, PR = D.profiles || {};
    const bucketLabel2 = {us_equity: 'US equity', intl_equity: 'International equity', bucket_bonds: 'Bond', bonds: 'Bond', cash: 'Cash', other: 'Other'};
    const detail = r => {
      const p = PR[r.symbol] || {}; const hist = PH[r.symbol] || [];
      const closes = hist.map(h => h.close); const hi = closes.length ? Math.max(...closes) : null, lo = closes.length ? Math.min(...closes) : null;
      const first = closes.length ? closes[0] : null; const yr = (first && r.price) ? r.price / first - 1 : null;
      const perAcct = (r.accounts || []).map(id => acctName[id] || id).join(', ') || '—';
      const kind = p.quote_type === 'EQUITY' ? 'Stock' : p.quote_type === 'ETF' ? 'ETF' : p.quote_type === 'MUTUALFUND' ? 'Mutual fund' : p.quote_type === 'MONEYMARKET' ? 'Money market fund' : (p.quote_type || 'Holding');
      const links = [];
      links.push(`<a href="https://finance.yahoo.com/quote/${encodeURIComponent(r.symbol)}" target="_blank" rel="noopener">Yahoo Finance quote</a>`);
      if (p.quote_type === 'EQUITY') links.push(`<a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${encodeURIComponent(r.symbol)}&type=10-K&owner=include&count=10" target="_blank" rel="noopener">SEC filings</a>`);
      if (p.website) links.push(`<a href="${F.esc(p.website)}" target="_blank" rel="noopener">Company website</a>`);
      const box = F.modal(`<h3>${F.esc(r.symbol)} <span class="muted" style="font-weight:400">${F.esc(p.name || r.name || '')}</span></h3>
        <p class="sub" style="margin:0 0 8px">${F.esc(kind)}${p.bucket ? ' · ' + F.esc(bucketLabel2[p.bucket] || p.bucket) : ''}${p.sector && p.sector !== 'ETF' ? ' · ' + F.esc(p.sector) : ''}${p.category ? ' · ' + F.esc(p.category) : ''}${p.country ? ' · ' + F.esc(p.country) : ''}</p>
        ${p.summary ? `<p style="font-size:13px;color:var(--ink2);margin:0 0 10px">${F.esc(p.summary)}</p>` : '<p class="muted" style="font-size:13px">No description available for this holding.</p>'}
        <div class="kv"><dt>Units</dt><dd>${F.num(r.units, 3)}</dd><dt>Price</dt><dd>${F.money(r.price)}</dd><dt>Value</dt><dd>${F.money(r.market_value)} (${F.pct(r.weight)} of total)</dd>
          <dt>Cost basis</dt><dd>${F.isNum(r.cost_basis) ? F.money(r.cost_basis) : '—'}</dd><dt>Unrealized</dt><dd class="${F.cls(r.unrealized_pnl)}">${F.moneyS(r.unrealized_pnl)}${F.isNum(r.unrealized_pnl_pct) ? ' (' + F.pct(r.unrealized_pnl_pct, 1, true) + ')' : ''}</dd>
          <dt>Accounts</dt><dd>${F.esc(perAcct)}</dd>
          <dt>Past year</dt><dd>${yr !== null ? `<span class="${F.cls(yr)}">${F.pct(yr, 1, true)}</span>` : '—'}${hi !== null ? ` · range ${F.money(lo)} to ${F.money(hi)}` : ''}</dd></div>
        <h2 style="margin-top:8px">One-year price history</h2><div id="mchart"></div>
        <p class="note" style="margin-top:8px">${links.join(' · ')}</p>`);
      const chart = box.querySelector('#mchart');
      if (hist.length > 1) F.lines(chart, {series: [{name: r.symbol, points: hist.map(h => [Date.parse(h.date), h.close]), color: F.S[0], area: true}], xIsDate: true, yFmt: v => F.money(v, 2), height: 220, aria: `${r.symbol} one-year price history`});
      else chart.innerHTML = '<span class="muted">No price history available.</span>';
    };
    tbl = F.table(g('holdings'), cols, rows, {sortKey: 'market_value', keep: true, onDraw: vis => {
      const narrowed = !!g('acct').value || !!g('q').value.trim(), cut = !holdAll && !narrowed && vis.length > HOLD_TOP;
      g('count').textContent = cut ? `top ${HOLD_TOP} of ${rows.length}` : `${vis.length} of ${rows.length}`;
      g('holdings').querySelectorAll('tbody tr').forEach((tr, i) => { tr.classList.add('clickable'); tr.tabIndex = 0; if (cut && i >= HOLD_TOP) tr.hidden = true; const open = () => detail(vis[i]); tr.addEventListener('click', open); tr.addEventListener('keydown', e => { if (e.key === 'Enter') open(); }); });
      const mb = g('hold-more'); mb.hidden = narrowed || vis.length <= HOLD_TOP; mb.textContent = holdAll ? `Show top ${HOLD_TOP}` : `View all ${vis.length} holdings`; }});
    // movers
    const M = D.movers || {up: [], down: []};
    // one dollar scale, largest gain to largest loss, so the losers end with the biggest drop
    const mv = [...(M.up || []), ...(M.down || [])].sort((a, b) => (b.day_change || 0) - (a.day_change || 0));
    const N = D.news || {};
    if (!mv.length) g('movers').innerHTML = '<span class="muted">no quote data</span>';
    else {
      const root = g('movers'); root.innerHTML = '';
      const max = Math.max(...mv.map(m => Math.abs(m.day_change || 0)), 1e-9);
      for (const m of mv) {
        const row = F.el('div', {class: 'bar'});
        row.appendChild(F.el('span', {class: 'l'}, `<b>${F.esc(m.symbol)}</b>`));
        const track = F.el('div', {class: 'track'}); const fill = F.el('div', {class: 'fill'});
        fill.style.width = (100 * Math.abs(m.day_change || 0) / max) + '%'; fill.style.background = m.day_change >= 0 ? 'var(--up)' : 'var(--down)';
        track.appendChild(fill); row.appendChild(track);
        row.appendChild(F.el('span', {class: 'n ' + F.cls(m.day_change_pct)}, `${F.moneyS(m.day_change)} · ${F.pct(m.day_change_pct, 2, true)}${m.day_change_proxy ? ' est.' : ''}`));
        root.appendChild(row);
        const items = N[m.symbol] || [];
        const ul = F.el('ul', {class: 'news'});
        if (D.news && !m.day_change_proxy && !items.length) ul.appendChild(F.el('li', {class: 'muted'}, 'no dated story in the last 7 days'));
        for (const n of items) {
          const when = n.published ? new Date(n.published).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'}) : '';
          const title = n.url ? `<a href="${F.esc(n.url)}" target="_blank" rel="noopener">${F.esc(n.title)}</a>` : F.esc(n.title);
          ul.appendChild(F.el('li', {}, `<span class="muted">${F.esc(when)}${n.publisher ? ' · ' + F.esc(n.publisher) : ''}</span> ${title}`));
        }
        if (ul.childElementCount) root.appendChild(ul);
      }
    }
    // events
    if (Array.isArray(D.events) && D.events.length) { g('events-card').hidden = false;
      g('events').innerHTML = '<table><thead><tr><th class="l">Date</th><th class="l">Holding or account</th><th class="l">Event</th></tr></thead><tbody>' + D.events.map((e, i) => `<tr${i >= EV_TOP && !evAll ? ' hidden' : ''}><td class="l">${F.esc(e.date)}</td><td class="l">${F.esc(e.symbol)}</td><td class="l">${F.esc(e.label || String(e.type || '').replace('_', '-'))}</td></tr>`).join('') + '</tbody></table>';
      drawEvents(); }
    // comparison
    const K = D.comparison;
    if (K && K.total_value) { g('compare-card').hidden = false; const tv = K.total_value;
      g('compare-line').textContent = `Since ${K.since} (${K.days} days ago): ${F.money(tv.before)} → ${F.money(tv.after)} (${F.moneyS(tv.delta)}, ${F.pct(tv.delta_pct, 2, true)})`;
      const syms = K.symbols || [];
      g('compare').innerHTML = syms.length ? '<table><thead><tr><th class="l">Symbol</th><th>Before</th><th>After</th><th>Change</th><th>%</th></tr></thead><tbody>' + syms.map(s => `<tr><td class="l">${F.esc(s.symbol)}</td><td>${F.money(s.before)}</td><td>${F.money(s.after)}</td><td class="${F.cls(s.delta)}">${F.moneyS(s.delta)}</td><td class="${F.cls(s.delta_pct)}">${F.pct(s.delta_pct, 2, true)}</td></tr>`).join('') + '</tbody></table>' + (K.n_more ? `<p class="note">${K.n_more} more symbols not shown</p>` : '') : ''; }
    // card help: what each card answers and how its figures are built
    const dot = sev => `<span class="dot" style="display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:var(${sev === 'alert' ? '--down' : sev === 'notice' ? '--warn' : '--s1'})"></span>`;
    F.help(g('headlines-card'), {lead: 'What changed since the last brief, gathered from your other finance skills, newest first.',
      sections: [{title: 'Reading a headline', html: `<p>${dot('alert')}Red is an alert: something with a date or a threshold that needs attention soon.</p><p>${dot('notice')}Amber is a notice: a change worth knowing about.</p><p>${dot('info')}Blue is information.</p><p>A NEW tag means it was not in the last brief. Click a headline for the answer behind it; the sources line at the bottom shows which skills took part.</p>`}]});
    const topA = [...accts].sort((a, b) => (b.total_value || 0) - (a.total_value || 0)), shownA = topA.slice(0, 3), restA = topA.slice(3).reduce((t, a) => t + (a.total_value || 0), 0);
    F.help(g('accounts-card'), {lead: 'How each account moved today, then its value and share of everything you hold. An est. marks a move partly estimated from a public fund that tracks the same index.',
      sections: accts.length ? [{title: 'How the total adds up', html: F.flow([...shownA.map((a, i) => ({op: i ? '+' : undefined, label: a.name || a.account_id, value: F.moneyC(a.total_value)})),
        ...(restA ? [{op: '+', label: `${topA.length - 3} more`, value: F.moneyC(restA)}] : []), {op: '=', label: 'total value', value: F.moneyC(T.total_value)}])}] : []});
    F.help(g('alloc-card'), {lead: 'How the money splits between US stocks, international stocks, bonds, cash and other.',
      sections: [{title: 'Cash', html: `<p>Money-market funds count as cash here, because they hold short-term government and bank debt and keep a steady $1 price. Cash and money-market funds together are ${F.pct(cashPct)} of the total.</p>`},
        {title: 'The concentration line', html: `<p>HHI adds up the square of every holding's weight: near 0 means many small holdings, 1 means a single holding. A large fund is spread across many companies, so the single-stock line below it is the one that measures concentration in individual names.</p>`}]});
    const SE2 = D.sector_exposure, topSec = SE2 && SE2.sectors ? Object.entries(SE2.sectors).sort((a, b) => b[1].weight - a[1].weight)[0] : null;
    F.help(g('sector-card'), {lead: 'Which industries your money is in, counting the companies inside your funds as well as stocks held directly.',
      sections: topSec && F.isNum(topSec[1].direct) ? [{title: `How ${topSec[0]} adds up`, html: F.flow([{label: 'stocks held directly', value: F.pct(topSec[1].direct)}, {op: '+', label: 'through funds', value: F.pct(topSec[1].weight - topSec[1].direct)}, {op: '=', label: topSec[0], value: F.pct(topSec[1].weight)}]) + '<p>Bonds, cash and funds without sector data are left out of the bars.</p>'}, {title: 'Today and vs cost', html: '<p>Today is the day’s move of the stocks you hold directly in the sector; vs cost is their gain or loss against what you paid, counting only holdings with a cost basis. A fund spans many sectors and its move is not split between them, so funds get one row of their own.</p>'}] : []});
    F.help(g('movers-card'), {lead: 'The holdings that moved your total most today, by dollar change, with the percentage beside each. An est. marks a fund priced from a public fund that tracks the same index; it gets no stories.',
      sections: [{title: 'The stories underneath', html: '<p>Each story is the newest one dated in the last seven days for that symbol. It is context for the move, not a statement of its cause.</p>'}]});
    const topH = rows.length ? [...rows].sort((a, b) => (b.market_value || 0) - (a.market_value || 0)).find(r => F.isNum(r.cost_basis) && F.isNum(r.market_value) && Math.abs(r.market_value - r.cost_basis) >= 1) : null;
    F.help(g('holdings-card'), {lead: 'Every position, largest first. Sort by any column, filter by account, and click a row for details.',
      sections: topH ? [{title: `Unrealized gain or loss, using ${topH.symbol}`, html: F.flow([{label: 'value today', value: F.money(topH.market_value)}, {op: '−', label: 'what you paid', value: F.money(topH.cost_basis)}, {op: '=', label: 'unrealized', value: F.moneyS(topH.market_value - topH.cost_basis)}]) + '<p>Unrealized means on paper: nothing is taxed or locked in until you sell.</p>'}] : []});
    F.help(g('events-card'), {lead: 'Upcoming earnings reports and dividend dates for what you hold, and the next payment on each loan or card you recorded.',
      sections: [{title: 'The three kinds of date', html: '<p>An earnings date is when the company reports results; prices often move more than usual around it. An ex-dividend date is the cutoff: own the shares before it to receive the next dividend. A fund has no announced date, so its date is marked expected: a year after the matching payment last year. A payment date comes from the last statement you recorded; when that statement is older, its due date is carried forward one month at a time.</p>'}]});
    if (K && K.total_value) F.help(g('compare-card'), {lead: 'How the total and each holding changed since the last saved snapshot.',
      sections: [{title: 'How the total moved', html: F.flow([{label: `on ${K.since}`, value: F.money(K.total_value.before)}, {op: '+', label: 'change', value: F.moneyS(K.total_value.delta)}, {op: '=', label: 'now', value: F.money(K.total_value.after)}]) + '<p>The change mixes market moves with any deposits, withdrawals or trades in between.</p>'}]});
    // flags
    const fl = D.flags || [];
    g('flags').innerHTML = fl.length ? fl.map(f => `<li><b>${F.esc(f.code)}</b>${F.esc(f.message)}</li>`).join('') : '<li class="muted">None</li>';
  };
  return {bind, draw};
})());
"""

PERF_SCRIPT = r"""
PAGE.add((() => {
  const D = window.DATA, F = FA, H = D.history || {};
  const g = id => document.getElementById(id);
  const card = g('perf-card');
  const series = H.series || [], bench = H.benchmarks || [], excluded = H.excluded || [];
  const hflags = H.flags || [];
  // the history is fixed at build time; only the flags list and the card's help are drawn again on a tick
  const drawFlags = () => {
    // history flags join the flags section
    const fl = (window.DATA.flags || []).concat(hflags);
    g('flags').innerHTML = fl.length ? fl.map(f => `<li><b>${F.esc(f.code)}</b>${F.esc(f.message)}</li>`).join('') : '<li class="muted">None</li>';
    F.help(card, {lead: 'How your money has grown compared with the S&P 500, the Nasdaq and the Dow over the range you pick, with deposits and withdrawals left out.',
      sections: [{title: 'What the lines are', html: '<p>Your line is a time-weighted return: it chains the gain or loss of each day, so adding or taking out money moves the balance but not the line. Dividends, interest, fees, realized gains and price moves all count. The market lines are total returns with dividends reinvested, using the SPY, QQQ and DIA funds as stand-ins for the S&amp;P 500, Nasdaq-100 and Dow.</p><p>Every line starts at 0% on the first day of the range, so the gap at the right edge is the difference in return over that range, in percentage points.</p>'},
        {title: 'Estimated accounts', html: '<p>Some funds, such as a 401(k) fund with no public price, have no daily price history. Their past values are estimated from a similar public fund, and the account is labelled with the fund used. Those lines are approximate.</p>'}]}); };
  if (!series.length) return {draw() {
    drawFlags();
    g('perf-controls').hidden = true; g('perf-summary').hidden = true;
    const why = hflags.length ? hflags.map(f => F.esc(f.message)).join('. ') + '.' : 'No performance history could be built.';
    g('perf-sub').innerHTML = `No history to chart yet: ${why} Run a statement import to build the ledger this chart is drawn from.`; }};
  const drawSub = () => g('perf-sub').textContent = 'Your return against the market over the range you pick, with deposits and withdrawals left out. Every line starts at 0%.';
  // which public funds stand in for an account's unpriced funds, from the PROXY_PRICED flags
  const proxyBy = {};
  for (const f of hflags) if (f.code === 'PROXY_PRICED') { const m = /^(.*?): .* estimated from (\S+)$/.exec(f.message || ''); if (m) (proxyBy[m[1]] = proxyBy[m[1]] || new Set()).add(m[2]); }
  const estVia = s => { if (!s.estimated) return '';
    const px = new Set(); (s.accounts || [s.key]).forEach(id => (proxyBy[id] || []).forEach(x => px.add(x)));
    return px.size ? `estimated via ${[...px].sort().join('/')}` : 'estimated via proxy ETFs'; };
  const acctName = id => { const a = (D.accounts || []).find(x => x.account_id === id); return a && a.name ? a.name : id; };
  const sel = g('perf-account');
  const options = () => { series.forEach(s => { const o = F.el('option', {value: s.key}, ''); o.textContent = s.label + (s.estimated ? ` (${estVia(s)})` : ''); sel.appendChild(o); });
    excluded.forEach(x => { const o = F.el('option', {value: '', disabled: '', title: x.reason || ''}, ''); o.textContent = `${acctName(x.account_id)} (left out)`; sel.appendChild(o); }); };
  const iso = d => d.toISOString().slice(0, 10);
  // a range's start day; months subtract with the day clamped (Mar 31 - 1M is Feb 28/29, Feb 29 - 1Y is Feb 28)
  const startOf = (r, end) => { const d = new Date(end + 'T00:00:00Z');
    if (r === 'YTD') return `${d.getUTCFullYear()}-01-01`;
    if (r === 'All') return '0000-00-00';
    const m = d.getUTCFullYear() * 12 + d.getUTCMonth() - (r === '1M' ? 1 : r === '3M' ? 3 : 12), y = Math.floor(m / 12), mo = m % 12;
    const last = new Date(Date.UTC(y, mo + 1, 0)).getUTCDate();
    return iso(new Date(Date.UTC(y, mo, Math.min(d.getUTCDate(), last)))); };
  const RANGES = ['1M', '3M', 'YTD', '1Y', 'All'];
  let cur = series.find(s => s.key === 'combined') || series[0], range = 'All';
  const endOf = s => s.points[s.points.length - 1][0], firstOf = s => s.points[0][0];
  // every line is rebased to its value at its last point on or before the range start, so the range's first
  // day's move counts (history.py's headline uses the same rule). The portfolio clamps to its first point;
  // a benchmark with no point on or before the portfolio's base day is not drawn rather than based later.
  const baseIdx = (pts, from) => { let i = -1; for (let k = 0; k < pts.length && pts[k][0] <= from; k++) i = k; return i; };
  const rebased = (pts, i) => { if (i < 0 || !(pts[i][1] > 0)) return [];
    const base = pts[i][1]; return pts.slice(i).map(p => [Date.parse(p[0]), p[1] / base - 1]); };
  const COLORS = {SPY: F.S[1], QQQ: F.S[2], DIA: F.S[3]};
  const bar = g('perf-ranges');
  const drawChart = () => {
    const end = endOf(cur);
    bar.querySelectorAll('button').forEach(b => { const r = b.dataset.range; b.disabled = r !== 'All' && startOf(r, end) < firstOf(cur);
      b.title = b.disabled ? `History starts ${new Date(firstOf(cur)).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'})}` : '';
      b.setAttribute('aria-pressed', r === range ? 'true' : 'false'); });
    const mine = rebased(cur.points, Math.max(0, baseIdx(cur.points, startOf(range, end)))), note = g('perf-note');
    if (mine.length < 2) { g('perf-chart').innerHTML = '<span class="muted">Not enough history in this range.</span>'; g('perf-summary').textContent = ''; note.textContent = ''; return; }
    const baseDay = iso(new Date(mine[0][0]));  // the benchmarks start where the portfolio line does
    const lines = [{name: cur.label, points: mine, color: F.S[0], width: 2.6}];
    bench.forEach((b, i) => { const pts = rebased(b.points, baseIdx(b.points, baseDay)); if (pts.length > 1) lines.push({name: b.label, points: pts, color: COLORS[b.symbol] || F.S[4 + i % 4], width: 1.8, symbol: b.symbol}); });
    const last = l => l.points[l.points.length - 1][1];
    const sg = v => `<span class="${F.cls(v)}">${F.pct(v, 1, true)}</span>`;
    const spy = lines.find(l => l.symbol === 'SPY');
    let sum = `Your portfolio ${sg(last(lines[0]))}` + lines.slice(1).map(l => ` · ${F.esc(l.name)} ${sg(last(l))}`).join('');
    if (spy) { const d = (last(lines[0]) - last(spy)) * 100;
      sum += ` · <b>${d > 0 ? '+' : d < 0 ? '−' : ''}${Math.abs(d).toFixed(1)} pts vs. ${F.esc(spy.name)}</b>`; }
    g('perf-summary').innerHTML = sum;
    // drawn at the card's own width, so a half-row card keeps full-size labels
    F.lines(g('perf-chart'), {series: lines, xIsDate: true, yFmt: v => F.pct(v, 1, true), zeroLine: true, height: 210, width: Math.max(320, g('perf-chart').clientWidth || 960),
      // under 520px six full dates collide: a range under four months names the day (Nov 18), a longer
      // one the month and year (Feb '26)
      xFmt: g('perf-chart').clientWidth >= 520 ? (x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: '2-digit', timeZone: 'UTC'}))
        : mine[mine.length - 1][0] - mine[0][0] < 120 * 864e5 ? (x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', timeZone: 'UTC'}))
        : (x => { const d = new Date(x); return `${d.toLocaleDateString('en-US', {month: 'short', timeZone: 'UTC'})} '${String(d.getUTCFullYear()).slice(2)}`; }),
      aria: `${cur.label} return against the S&P 500, Nasdaq and Dow since ${baseDay}`});
    const est = estVia(cur);
    note.textContent = (est ? `${cur.label}: ${est}; its past values are approximate. ` : '') + `Lines start at 0% on ${baseDay}.`;
  };
  let perfRO = null;
  return {
    bind() {
      options();
      RANGES.forEach(r => { const b = F.el('button', {type: 'button', class: 'chip', 'data-range': r}, r); b.addEventListener('click', () => { if (b.disabled) return; range = r; drawChart(); }); bar.appendChild(b); });
      sel.addEventListener('change', () => { cur = series.find(s => s.key === sel.value) || cur; if (range !== 'All' && startOf(range, endOf(cur)) < firstOf(cur)) range = 'All'; drawChart(); });
      sel.value = cur.key; range = startOf('1M', endOf(cur)) >= firstOf(cur) ? '1M' : 'All';  // opens on the last month
    },
    draw() {
      drawFlags(); drawSub(); drawChart();
      if (perfRO) return;
      let perfW = g('perf-chart').clientWidth;
      perfRO = new ResizeObserver(() => { const w = g('perf-chart').clientWidth; if (w && w !== perfW) { perfW = w; drawChart(); } });
      perfRO.observe(g('perf-chart'));
    }};
})());
"""


def _cut(body: str, start: str, end: str) -> str:
    """The text from ``start`` up to and including the first ``end`` after it."""
    i = body.index(start)
    return body[i:body.index(end, i) + len(end)]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"render_brief.py: {message}")


def build(snapshot: dict, summary: dict | None = None, history: dict | None = None) -> str:
    if not isinstance(snapshot, dict) or "totals" not in snapshot:
        raise InvalidInput("input must be a snapshot.py result (a JSON object with totals)")
    chart = (summary or {}).get("chart")
    if chart == "vs_market" and history is None:
        raise InvalidInput("summary chart 'vs_market' needs --history: the index moves come from history_report.py")
    body = BODY.replace("{{SUMMARY}}", summary_card.card_html(summary))
    script = SCRIPT
    if chart:
        body = summary_card.CHART_CSS + body
        script = SCRIPT + summary_card.CHART_JS + CHART_SCRIPT
    if history is None:
        return page.render(TITLE, snapshot, summary_card.with_card_notes(body, summary), script)
    if not isinstance(history, dict) or not isinstance(history.get("series"), list):
        raise InvalidInput("history must be a history_report.py result (a JSON object with series)")
    # Space in the first screen is the scarcest on the page: the chart sits beside Headlines, and
    # Accounts beside Upcoming events, so no card leaves half a row empty. Movers follows full width.
    hl, acct = _cut(body, '<section class="card" id="headlines-card"', '</details></section>\n'), _cut(body, '  <div class="card" id="accounts-card"', '</div></div>\n')
    movers, events = _cut(body, '<section class="card" id="movers-card"', '</section>\n'), _cut(body, '<section class="card" id="events-card"', '</section>\n')
    old = '<div class="grid2">\n' + hl + acct + '</div>\n' + movers + events
    if old not in body:
        raise AssertionError("render_brief.py: the Headlines, Accounts, Movers and Events block moved")
    new = ('<div class="grid2 pair">\n' + hl + PERF_CARD + '\n</div>\n'
           '<div class="grid2 pair">\n' + acct + events + '</div>\n' + movers)
    body = body.replace(old, new, 1)
    # beside the chart, Headlines has room for seven rows before View all
    if "const HL_TOP = 3;" not in script:
        raise AssertionError("render_brief.py: HL_TOP moved")
    script = script.replace("const HL_TOP = 3;", "const HL_TOP = 7;", 1)
    return page.render(TITLE, {**snapshot, "history": history}, summary_card.with_card_notes(body, summary), script + PERF_SCRIPT)


def main(argv: list[str] | None = None) -> int:
    def go(args: list[str]) -> dict:
        p = _Parser(prog="render_brief.py", add_help=False)
        p.add_argument("--in", dest="inp", default=None)
        p.add_argument("--out", required=True)
        p.add_argument("--summary", default=None)
        p.add_argument("--history", default=None)
        ns = p.parse_args(args)
        try:
            raw = Path(ns.inp).read_text(encoding="utf-8") if ns.inp else sys.stdin.read()
            snapshot = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise InvalidInput(f"could not read snapshot JSON: {exc}") from exc
        summary = summary_card.load(ns.summary, TARGETS, CHARTS) if ns.summary else None
        history = None
        if ns.history:
            try:
                history = json.loads(Path(ns.history).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise InvalidInput(f"could not read history JSON: {exc}") from exc
        out = page.write(ns.out, build(snapshot, summary, history))
        return {"out": str(out), "title": TITLE, "positions": len(snapshot.get("positions") or []), "flags": len(snapshot.get("flags") or []),
                "headlines": len(snapshot.get("headlines") or [])}

    return output.run(go, argv)


if __name__ == "__main__":
    sys.exit(main())

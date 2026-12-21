"""render_brief.py --history: the "Performance vs. the market" card."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from datetime import date, timedelta

import pytest
from page_dom import audit_html, requires_chrome
from scripts_util import PLUGIN_ROOT, load_script, run_json

SCRIPT = "portfolio-analysis/scripts/render_brief.py"
SNAP = json.loads((PLUGIN_ROOT / "docs/samples/portfolio-brief.json").read_text())
PRE_CHANGE = "fb92481"  # the commit before the card existed
PRE_LIVE = "b06b4db"  # the commit before the page script became PAGE.add parts with a repeatable draw


def _history(days: int = 400, *, estimated: bool = True, series: bool = True) -> dict:
    start = date(2026, 11, 18) - timedelta(days=days)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days + 1)]

    def pts(rate: float) -> list:
        return [[d, round(1.0 + rate * i, 5), round(1000 * (1 + rate * i), 2)] for i, d in enumerate(dates)]

    def bench(sym: str, label: str, rate: float) -> dict:
        return {"symbol": sym, "label": label, "points": [[d, round(1.0 + rate * i, 5)] for i, d in enumerate(dates)]}

    flags = [{"code": "SHORT_HISTORY", "message": "acct-b: only 20 days of history"}]
    out = {"as_of": "2026-11-18", "series": [], "benchmarks": [bench("SPY", "S&P 500", 0.0004), bench("QQQ", "Nasdaq", 0.0005),
           bench("DIA", "Dow", 0.0003)], "excluded": [{"account_id": "acct-x", "reason": "NO_HISTORY: run statement-import"}],
           "flags": flags}
    if series:
        out["series"] = [
            {"key": "combined", "label": "All accounts", "start": dates[0], "estimated": estimated, "accounts": ["acct-a", "acct-b"], "points": pts(0.0003)},
            {"key": "acct-a", "label": "Brokerage", "start": dates[0], "estimated": False, "points": pts(0.0002)},
            {"key": "acct-b", "label": "401(k)", "start": dates[0], "estimated": estimated, "points": pts(0.0004)},
        ]
        if estimated:
            flags.append({"code": "PROXY_PRICED", "message": "acct-b: ONN5 has no public price; history estimated from VOO"})
    else:
        out["flags"] = [{"code": "LEDGER_EMPTY", "message": "the ledger has no transactions"}]
    return out


def _old_build(tmp_path, commit: str = PRE_CHANGE):
    try:
        src = subprocess.run(["git", "show", f"{commit}:skills/portfolio-analysis/scripts/render_brief.py"], cwd=PLUGIN_ROOT,
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"commit {commit} not available")
    # the old file finds lib/ relative to its own location; point it at the real one
    src = src.replace('Path(__file__).resolve().parents[3] / "lib"', repr(str(PLUGIN_ROOT / "lib")).join(['Path(', ')']))
    f = tmp_path / f"render_brief_{commit}.py"
    f.write_text(src, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(f"render_brief_{commit}", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build


# Deliberate page changes made after PRE_CHANGE, outside the history card: (old text, new text).
LATER_CHANGES = [
    ("<p class=\"sub\">Earnings and dividend dates coming up for what you hold.</p>",
     "<p class=\"sub\">Earnings and dividend dates for what you hold, and your next loan and card payments.</p>"),
    ("<th class=\"l\">Symbol</th><th class=\"l\">Type</th></tr></thead><tbody>' + D.events",
     "<th class=\"l\">Holding or account</th><th class=\"l\">Event</th></tr></thead><tbody>' + D.events"),
    ("${F.esc(e.type)}</td></tr>`)", "${F.esc(e.label || String(e.type || '').replace('_', '-'))}</td></tr>`)"),
    ("{lead: 'Upcoming earnings reports and dividend dates for what you hold.',",
     "{lead: 'Upcoming earnings reports and dividend dates for what you hold, and the next payment on each loan or card you recorded.',"),
    ("title: 'The two kinds of date', html: '<p>An earnings date is when the company reports results; prices often move more than usual around it. An ex-dividend date is the cutoff: own the shares before it to receive the next dividend.</p>'",
     "title: 'The three kinds of date', html: '<p>An earnings date is when the company reports results; prices often move more than usual around it. An ex-dividend date is the cutoff: own the shares before it to receive the next dividend. A fund has no announced date, so its date is marked expected: a year after the matching payment last year. A payment date comes from the last statement you recorded; when that statement is older, its due date is carried forward one month at a time.</p>'"),
    ("const mv = [...(M.up || []).map(m => ({...m, dir: 1})), ...(M.down || []).map(m => ({...m, dir: -1}))];",
     "// one scale, largest gain to largest loss, so the losers end with the biggest drop\n  const mv = [...(M.up || []), ...(M.down || [])].sort((a, b) => (b.day_change_pct || 0) - (a.day_change_pct || 0));"),
    # the total tiles moved to the top, above the summary card and Headlines
    ('<div id="explain"></div>\n', '<div id="explain"></div>\n<div class="tiles" id="tiles"></div>\n'),
    ('</details></section>\n<div class="tiles" id="tiles"></div>\n<div class="grid2">', '</details></section>\n<div class="grid2">'),
    # Holdings shows the top ten and Upcoming events the next eight, each with a View all toggle
    ("<style>#holdings td.l{white-space:normal;min-width:120px}</style>",
     "<style>#holdings td.l{white-space:normal;min-width:120px}#hold-more,#ev-more{margin-top:10px}</style>"),
    ("  <div class=\"twrap\" id=\"holdings\"></div>\n</section>",
     "  <div class=\"twrap\" id=\"holdings\"></div>\n  <button type=\"button\" class=\"chip\" id=\"hold-more\" hidden></button>\n</section>"),
    ("<div class=\"twrap\" id=\"events\"></div></section>",
     "<div class=\"twrap\" id=\"events\"></div><button type=\"button\" class=\"chip\" id=\"ev-more\" hidden></button></section>"),
    ("  const tbl = F.table(g('holdings'), cols, rows, {sortKey: 'market_value', onDraw: vis => { g('count').textContent = `${vis.length} of ${rows.length}`;\n    g('holdings').querySelectorAll('tbody tr').forEach((tr, i) => { tr.classList.add('clickable'); tr.tabIndex = 0; const open = () => detail(vis[i]); tr.addEventListener('click', open); tr.addEventListener('keydown', e => { if (e.key === 'Enter') open(); }); }); }});\n",
     "  // the ten largest by default; a search or an account filter shows every match\n  const HOLD_TOP = 10;\n  let holdAll = false;\n  const tbl = F.table(g('holdings'), cols, rows, {sortKey: 'market_value', onDraw: vis => {\n    const narrowed = !!g('acct').value || !!g('q').value.trim(), cut = !holdAll && !narrowed && vis.length > HOLD_TOP;\n    g('count').textContent = cut ? `top ${HOLD_TOP} of ${rows.length}` : `${vis.length} of ${rows.length}`;\n    g('holdings').querySelectorAll('tbody tr').forEach((tr, i) => { tr.classList.add('clickable'); tr.tabIndex = 0; if (cut && i >= HOLD_TOP) tr.hidden = true; const open = () => detail(vis[i]); tr.addEventListener('click', open); tr.addEventListener('keydown', e => { if (e.key === 'Enter') open(); }); });\n    const mb = g('hold-more'); mb.hidden = narrowed || vis.length <= HOLD_TOP; mb.textContent = holdAll ? `Show top ${HOLD_TOP}` : `View all ${vis.length} holdings`; }});\n  g('hold-more').addEventListener('click', () => { holdAll = !holdAll; tbl.redraw(); });\n"),
    ("    g('events').innerHTML = '<table><thead><tr><th class=\"l\">Date</th><th class=\"l\">Holding or account</th><th class=\"l\">Event</th></tr></thead><tbody>' + D.events.map(e => `<tr><td class=\"l\">${F.esc(e.date)}</td><td class=\"l\">${F.esc(e.symbol)}</td><td class=\"l\">${F.esc(e.label || String(e.type || '').replace('_', '-'))}</td></tr>`).join('') + '</tbody></table>'; }\n",
     "    const EV_TOP = 8;  // the next eight by date; the rest behind View all\n    g('events').innerHTML = '<table><thead><tr><th class=\"l\">Date</th><th class=\"l\">Holding or account</th><th class=\"l\">Event</th></tr></thead><tbody>' + D.events.map((e, i) => `<tr${i >= EV_TOP ? ' hidden' : ''}><td class=\"l\">${F.esc(e.date)}</td><td class=\"l\">${F.esc(e.symbol)}</td><td class=\"l\">${F.esc(e.label || String(e.type || '').replace('_', '-'))}</td></tr>`).join('') + '</tbody></table>';\n    if (D.events.length > EV_TOP) { const b = g('ev-more'); let all = false; b.hidden = false;\n      const label = () => { b.textContent = all ? `Show next ${EV_TOP}` : `View all ${D.events.length} events`; }; label();\n      b.addEventListener('click', () => { all = !all; g('events').querySelectorAll('tbody tr').forEach((tr, i) => { if (i >= EV_TOP) tr.hidden = !all; }); label(); }); } }\n"),
    # Headlines and Accounts share a row, Allocation sits beside Sector exposure and Movers runs full width
    ("#hold-more,#ev-more{margin-top:10px}</style>", "#hold-more,#ev-more{margin-top:10px}.grid2>section{margin-bottom:0}</style>"),
    ('\n<section class="card" id="headlines-card" hidden>', '\n<div class="grid2">\n<section class="card" id="headlines-card" hidden>'),
    ('</details></section>\n<div class="grid2">\n  <div class="card" id="accounts-card">',
     '</details></section>\n  <div class="card" id="accounts-card">'),
    ('<div id="accounts"></div></div>\n  <div class="card" id="alloc-card">',
     '<div id="accounts"></div></div>\n</div>\n<div class="grid2">\n  <div class="card" id="alloc-card">'),
    ('<p class="note" id="conc"></p></div>\n</div>\n<div class="grid2">\n  <div class="card" id="sector-card">',
     '<p class="note" id="conc"></p></div>\n  <div class="card" id="sector-card">'),
    ('<div id="sectors"></div></div>\n  <div class="card" id="movers-card">',
     '<div id="sectors"></div></div>\n</div>\n<section class="card" id="movers-card">'),
    ('<div id="movers"></div></div>\n</div>', '<div id="movers"></div></section>'),
    # what moved comes first: Movers and Events under Accounts, accounts lead with the day's move, movers by dollars
    ('<section class="card" id="movers-card"><h2>Movers today</h2><p class="sub">The holdings that moved most today, with the newest dated story for each.</p><div id="movers"></div></section>\n',
     ''),
    ('<section class="card" id="events-card" hidden><h2>Upcoming events</h2><p class="sub">Earnings and dividend dates for what you hold, and your next loan and card payments.</p><div class="twrap" id="events"></div><button type="button" class="chip" id="ev-more" hidden></button></section>\n',
     ''),
    ('  <div class="card" id="accounts-card"><h2>Accounts</h2><p class="sub">Each connected account’s value and its share of the total.</p><div id="accounts"></div></div>\n</div>\n',
     '  <div class="card" id="accounts-card"><h2>Accounts</h2><p class="sub">How each account moved today, with its value and share of the total.</p><div id="accounts"></div></div>\n</div>\n<section class="card" id="movers-card"><h2>Movers today</h2><p class="sub">The holdings that moved your total most today, in dollars, with the newest dated story for each stock.</p><div id="movers"></div></section>\n<section class="card" id="events-card" hidden><h2>Upcoming events</h2><p class="sub">Earnings and dividend dates for what you hold, and your next loan and card payments.</p><div class="twrap" id="events"></div><button type="button" class="chip" id="ev-more" hidden></button></section>\n'),
    ("  F.bars(g('accounts'), accts.map((a, i) => ({label: a.name || a.account_id, share: a.weight, color: F.S[i % 8], text: F.money(a.total_value, 0) + ' · ' + F.pct(a.weight),\n",
     "  // the day's move leads each row; value and share follow. '—' when an older snapshot or an\n  // unquoted account has no day figure, est. when part of it comes from a proxy ETF\n  const acctDay = a => F.isNum(a.day_change) ? `${F.moneyS(a.day_change)} (${F.pct(a.day_change_pct, 2, true)})${a.day_change_estimated ? ' est.' : ''}` : '—';\n  F.bars(g('accounts'), accts.map((a, i) => ({label: a.name || a.account_id, share: a.weight, color: F.S[i % 8], text: acctDay(a) + ' · ' + F.money(a.total_value, 0) + ' · ' + F.pct(a.weight),\n"),
    ("    tip: `<b>${F.esc(a.name)}</b> ${F.esc(a.institution_name || '')}<br>${F.esc(a.account_type || '')}${a.supports_trading ? ' · trading' : ' · read-only'}<br>cash ${F.money(a.cash)} · ${a.position_count ?? '—'} positions${F.isNum(a.cash_adjusted_for_money_market) && a.cash_adjusted_for_money_market > 0 ? ` · ${F.money(a.cash_adjusted_for_money_market)} held as a money-market fund` : ''}`})));\n  // allocation",
     "    tip: `<b>${F.esc(a.name)}</b> ${F.esc(a.institution_name || '')}<br>${F.esc(a.account_type || '')}${a.supports_trading ? ' · trading' : ' · read-only'}<br>cash ${F.money(a.cash)} · ${a.position_count ?? '—'} positions${F.isNum(a.cash_adjusted_for_money_market) && a.cash_adjusted_for_money_market > 0 ? ` · ${F.money(a.cash_adjusted_for_money_market)} held as a money-market fund` : ''}`})));\n  g('accounts').querySelectorAll('.bar .n').forEach((n, i) => { if (accts[i] && F.isNum(accts[i].day_change)) n.classList.add(F.cls(accts[i].day_change)); });\n  // allocation"),
    ('  // one scale, largest gain to largest loss, so the losers end with the biggest drop\n',
     '  // one dollar scale, largest gain to largest loss, so the losers end with the biggest drop\n'),
    ('  const mv = [...(M.up || []), ...(M.down || [])].sort((a, b) => (b.day_change_pct || 0) - (a.day_change_pct || 0));\n',
     '  const mv = [...(M.up || []), ...(M.down || [])].sort((a, b) => (b.day_change || 0) - (a.day_change || 0));\n'),
    ('    const max = Math.max(...mv.map(m => Math.abs(m.day_change_pct || 0)), 1e-9);\n',
     '    const max = Math.max(...mv.map(m => Math.abs(m.day_change || 0)), 1e-9);\n'),
    ("      fill.style.width = (100 * Math.abs(m.day_change_pct || 0) / max) + '%'; fill.style.background = m.day_change_pct >= 0 ? 'var(--up)' : 'var(--down)';\n",
     "      fill.style.width = (100 * Math.abs(m.day_change || 0) / max) + '%'; fill.style.background = m.day_change >= 0 ? 'var(--up)' : 'var(--down)';\n"),
    ("      row.appendChild(F.el('span', {class: 'n ' + F.cls(m.day_change_pct)}, `${F.pct(m.day_change_pct, 2, true)} · ${F.moneyS(m.day_change)}`));\n",
     "      row.appendChild(F.el('span', {class: 'n ' + F.cls(m.day_change_pct)}, `${F.moneyS(m.day_change)} · ${F.pct(m.day_change_pct, 2, true)}${m.day_change_proxy ? ' est.' : ''}`));\n"),
    ("      if (D.news && !items.length) ul.appendChild(F.el('li', {class: 'muted'}, 'no dated story in the last 7 days'));\n",
     "      if (D.news && !m.day_change_proxy && !items.length) ul.appendChild(F.el('li', {class: 'muted'}, 'no dated story in the last 7 days'));\n"),
    ("  F.help(g('accounts-card'), {lead: 'Each connected account’s value and its share of everything you hold.',\n",
     "  F.help(g('accounts-card'), {lead: 'How each account moved today, then its value and share of everything you hold. An est. marks a move partly estimated from a public fund that tracks the same index.',\n"),
    ("  F.help(g('movers-card'), {lead: 'The holdings that moved most today, by percentage, with the dollar change beside each.',\n",
     "  F.help(g('movers-card'), {lead: 'The holdings that moved your total most today, by dollar change, with the percentage beside each. An est. marks a fund priced from a public fund that tracks the same index; it gets no stories.',\n"),
    ("Movers are today's biggest percentage changes, with recent headlines as context.", 'Movers are the holdings that moved your total most today, in dollars, with recent headlines for stocks as context.'),
    # accounts as diverging bars of the day's move, value and share under the name, empty accounts hidden
    ('<style>#holdings td.l{white-space:normal;min-width:120px}#hold-more,#ev-more{margin-top:10px}.grid2>section{margin-bottom:0}</style>',
     '<style>#holdings td.l{white-space:normal;min-width:120px}#hold-more,#ev-more{margin-top:10px}.grid2>section{margin-bottom:0}#accounts{display:grid;grid-template-columns:minmax(0,180px) minmax(0,1fr) auto;gap:14px 12px;align-items:center;align-content:start}.acct-row{display:contents}#accounts>.note{grid-column:1/-1;margin:0}.acct-row .nm{display:block;color:var(--ink);font-weight:500}.acct-row .acct-sub{display:block;font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}.acct-track{position:relative;height:14px}.acct-axis{position:absolute;top:-4px;bottom:-4px;width:1px;background:var(--ring)}.acct-bar{position:absolute;top:0;height:14px}.acct-bar.up{border-radius:0 4px 4px 0}.acct-bar.down{border-radius:4px 0 0 4px}.acct-row .val{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--ink)}.acct-row .est{color:var(--muted)}@media (max-width:600px){#accounts{grid-template-columns:minmax(0,1fr) minmax(48px,25%) auto;gap:12px 8px}}</style>'),
    ("  // the day's move leads each row; value and share follow. '—' when an older snapshot or an\n  // unquoted account has no day figure, est. when part of it comes from a proxy ETF\n  const acctDay = a => F.isNum(a.day_change) ? `${F.moneyS(a.day_change)} (${F.pct(a.day_change_pct, 2, true)})${a.day_change_estimated ? ' est.' : ''}` : '—';\n  F.bars(g('accounts'), accts.map((a, i) => ({label: a.name || a.account_id, share: a.weight, color: F.S[i % 8], text: acctDay(a) + ' · ' + F.money(a.total_value, 0) + ' · ' + F.pct(a.weight),\n    tip: `<b>${F.esc(a.name)}</b> ${F.esc(a.institution_name || '')}<br>${F.esc(a.account_type || '')}${a.supports_trading ? ' · trading' : ' · read-only'}<br>cash ${F.money(a.cash)} · ${a.position_count ?? '—'} positions${F.isNum(a.cash_adjusted_for_money_market) && a.cash_adjusted_for_money_market > 0 ? ` · ${F.money(a.cash_adjusted_for_money_market)} held as a money-market fund` : ''}`})));\n  g('accounts').querySelectorAll('.bar .n').forEach((n, i) => { if (accts[i] && F.isNum(accts[i].day_change)) n.classList.add(F.cls(accts[i].day_change)); });\n",
     '  // the day\'s move as diverging bars on one zero axis: green right, red left; value and share sit\n  // under the name. \'—\' and no bar when an older snapshot or an unquoted account has no day figure,\n  // est. when part of it comes from a proxy ETF. An account worth under $1 that did not move is left out.\n  const visA = accts.filter(a => Math.abs(a.total_value || 0) >= 1 || (F.isNum(a.day_change) && a.day_change !== 0));\n  const hidA = accts.length - visA.length;\n  const movesA = visA.map(a => F.isNum(a.day_change) ? a.day_change : 0);\n  const loA = Math.min(0, ...movesA), hiA = Math.max(0, ...movesA), spanA = (hiA - loA) || 1, xA = v => (v - loA) / spanA * 100;\n  g(\'accounts\').innerHTML = visA.map(a => {\n    const d = a.day_change, has = F.isNum(d);\n    const bar = has && d !== 0 ? `<span class="acct-bar ${d > 0 ? \'up\' : \'down\'}" style="left:${Math.min(xA(0), xA(d))}%;width:${Math.max(Math.abs(xA(d) - xA(0)), 0.8)}%;background:${d > 0 ? \'var(--up)\' : \'var(--down)\'}"></span>` : \'\';\n    const val = has ? `${F.moneyS(d)} · ${F.pct(a.day_change_pct, 2, true)}${a.day_change_estimated ? \' <span class="est">est.</span>\' : \'\'}` : \'—\';\n    return `<div class="acct-row"><div><span class="nm">${F.esc(a.name || a.account_id)}</span><span class="acct-sub">${F.money(a.total_value, 0)} · ${F.pct(a.weight)}</span></div>` +\n      `<div class="acct-track"><span class="acct-axis" style="left:${xA(0)}%"></span>${bar}</div><div class="val">${val}</div></div>`;\n  }).join(\'\') + (hidA ? `<p class="note">${hidA} empty account${hidA === 1 ? \'\' : \'s\'} not shown</p>` : \'\');\n  g(\'accounts\').querySelectorAll(\'.acct-row\').forEach((row, i) => { const a = visA[i];\n    F.bindTip(row, `<b>${F.esc(a.name)}</b> ${F.esc(a.institution_name || \'\')}<br>${F.esc(a.account_type || \'\')}${a.supports_trading ? \' · trading\' : \' · read-only\'}<br>cash ${F.money(a.cash)} · ${a.position_count ?? \'—\'} positions${F.isNum(a.cash_adjusted_for_money_market) && a.cash_adjusted_for_money_market > 0 ? ` · ${F.money(a.cash_adjusted_for_money_market)} held as a money-market fund` : \'\'}`); });\n'),
    # Sector exposure becomes Sectors: each sector's day move and gain vs cost of the stocks held in it, funds as one row
    ('@media (max-width:600px){#accounts{grid-template-columns:minmax(0,1fr) minmax(48px,25%) auto;gap:12px 8px}}</style>',
     '@media (max-width:600px){#accounts{grid-template-columns:minmax(0,1fr) minmax(48px,25%) auto;gap:12px 8px}}#sectors.sec-perf{display:grid;grid-template-columns:max-content minmax(70px,1fr) auto auto auto;gap:7px 12px;align-items:center;font-size:13px}.sec-row{display:contents}.sec-row>*{white-space:nowrap}.sec-row .n{text-align:right;font-variant-numeric:tabular-nums}.sec-head>*{font-size:11.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}.sec-row.funds>span:first-child{color:var(--muted)}#sectors .track{display:flex;height:12px;background:var(--grid);border-radius:3px;overflow:hidden}#sectors .fill{height:100%;background:var(--s1)}#sectors .fill.via{opacity:.4}.sec-key{grid-column:1/-1;display:flex;gap:14px;font-size:12px;color:var(--muted)}.sec-key i{display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--s1);margin-right:5px;vertical-align:-1px}.sec-key i.via{opacity:.4}</style>'),
    ('<div class="card" id="sector-card"><h2>Sector exposure</h2>',
     '<div class="card" id="sector-card"><h2>Sectors</h2>'),
    ("  // sector exposure: looks through ETF/mutual-fund holdings when sector_exposure is present\n  const SE = D.sector_exposure;\n  if (SE && SE.sectors) {\n    const entries = Object.entries(SE.sectors).sort((a, b) => b[1].weight - a[1].weight);\n    const NS = SE.not_sectorized || {};\n    const missing = SE.missing_data || [];\n    const looked = SE.looked_through || [];\n    const proxied = looked.filter(s => s.indexOf(' (via ') !== -1).length;\n    let sub = `Looks through ${looked.length} funds` + (proxied > 0 ? ` (${proxied} via proxy)` : '') + ` (${F.pct(SE.equity_share)} of the portfolio sectorized) · ${F.pct(NS.bonds_and_cash)} bonds and cash, not sectorized`;\n    if (missing.length) sub += `, no data for ${missing.join(', ')}`;\n    g('sector-sub').textContent = sub;\n    F.bars(g('sectors'), entries.map(([k, v]) => ({label: k, share: v.weight, color: 'var(--s1)', text: `${F.pct(v.weight)} · ${F.pct(v.direct)} direct`,\n      tip: `<b>${F.esc(k)}</b> direct: ${F.esc((D.positions || []).filter(p => p.sector === k).map(p => p.symbol).join(', ') || '—')}<br>via funds: ${F.esc((v.funds || []).map(f => `${f.symbol} ${F.pct(f.weight)}`).join(', ') || '—')}`})));\n",
     '  // sectors: exposure looks through ETF/mutual-fund holdings when sector_exposure is present;\n  // today and vs cost are the stocks held directly in each sector, with funds as one row of their own\n  const SE = D.sector_exposure;\n  if (SE && SE.sectors) {\n    const entries = Object.entries(SE.sectors).sort((a, b) => b[1].weight - a[1].weight);\n    const NS = SE.not_sectorized || {};\n    const missing = SE.missing_data || [];\n    const looked = SE.looked_through || [];\n    const proxied = looked.filter(s => s.indexOf(\' (via \') !== -1).length;\n    let sub = `Exposure looks through ${looked.length} funds` + (proxied > 0 ? ` (${proxied} via proxy)` : \'\') + ` (${F.pct(SE.equity_share)} of the portfolio sectorized) · ${F.pct(NS.bonds_and_cash)} bonds and cash, not sectorized`;\n    if (missing.length) sub += `, no data for ${missing.join(\', \')}`;\n    sub += \'. Today and vs cost are the stocks you own in each sector; funds move as one row. Hover a row for the holdings.\';\n    g(\'sector-sub\').textContent = sub;\n    const box = g(\'sectors\'); box.innerHTML = \'\'; box.classList.add(\'sec-perf\');\n    const mv = (v, p) => F.isNum(v) ? `<span class="${F.cls(v)}">${F.moneyS(v, 0)}${F.isNum(p) ? \' (\' + F.pct(p, 1, true) + \')\' : \'\'}</span>` : \'—\';\n    const pc = (v, d) => F.isNum(v) ? `<span class="${F.cls(v)}">${F.pct(v, d, true)}</span>` : \'—\';\n    const holdTip = (title, P, extra) => `<b>${F.esc(title)}</b>` + ((P && P.holdings && P.holdings.length)\n      ? `<br>${F.money(P.market_value, 0)} held · today ${mv(P.day_change, P.day_change_pct)} · vs cost ${mv(P.unrealized_pnl, P.unrealized_pnl_pct)}` +\n        P.holdings.map(h => `<br><b>${F.esc(h.symbol)}</b> ${F.money(h.market_value, 0)} · today ${mv(h.day_change, h.day_change_pct)} · vs cost ${mv(h.unrealized_pnl, h.unrealized_pnl_pct)}`).join(\'\')\n      : \'<br>no stocks held directly\') + (extra || \'\');\n    const addRow = (cells, cls, tipHtml) => {\n      const row = document.createElement(\'div\'); row.className = \'sec-row\' + (cls ? \' \' + cls : \'\');\n      row.innerHTML = cells.map((c, k) => k === 1 ? c : `<span class="${k > 1 ? \'n\' : \'\'}">${c}</span>`).join(\'\');\n      if (tipHtml) [...row.children].forEach(c => F.bindTip(c, tipHtml));\n      box.appendChild(row);\n    };\n    box.insertAdjacentHTML(\'beforeend\', \'<div class="sec-key"><span><i></i>stocks you own</span><span><i class="via"></i>inside your funds</span></div>\');\n    addRow([\'Sector\', \'<span>Exposure</span>\', \'Weight\', \'Today\', \'Vs cost\'], \'sec-head\');\n    const maxW = Math.max(...entries.map(([, v]) => v.weight), 1e-9);\n    entries.forEach(([k, v]) => {\n      const P = v.performance;\n      const via = (v.funds || []).length ? `<br><span class="muted">via funds: ${F.esc(v.funds.map(f => `${f.symbol} ${F.pct(f.weight)}`).join(\', \'))}</span>` : \'\';\n      // one bar per sector: the solid part is stocks you own, the lighter part what your funds hold\n      addRow([F.esc(k), `<div class="track" aria-label="${F.esc(k)} ${F.pct(v.weight)}: ${F.pct(v.direct)} stocks you own, ${F.pct(v.via_funds)} inside your funds"><div class="fill" style="width:${100 * v.direct / maxW}%"></div><div class="fill via" style="width:${100 * v.via_funds / maxW}%"></div></div>`,\n        F.pct(v.weight), pc(P && P.day_change_pct, 2), pc(P && P.unrealized_pnl_pct, 1)], \'\',\n        holdTip(k, P, `<br><span class="muted">exposure ${F.pct(v.weight)}: ${F.pct(v.direct)} stocks you own, ${F.pct(v.via_funds)} inside your funds</span>` + via));\n    });\n    const FO = SE.funds_and_other_performance;\n    if (FO && FO.holdings && FO.holdings.length) addRow([\'Funds and other\', \'<span></span>\', F.pct(FO.weight), pc(FO.day_change_pct, 2), pc(FO.unrealized_pnl_pct, 1)], \'funds\',\n      holdTip(\'Funds and other\', FO, \'<br><span class="muted">funds span sectors, so their moves are not split by sector</span>\'));\n'),
    ('bonds, cash and funds without sector data sit outside the sector bars.',
     'bonds, cash and funds without sector data sit outside the sector bars. Beside each sector is how the stocks you hold in it did today and against what you paid; hover a row for the holdings.'),
    ("<p>Bonds, cash and funds without sector data are left out of the bars.</p>'}] : []});",
     "<p>Bonds, cash and funds without sector data are left out of the bars.</p>'}, {title: 'Today and vs cost', html: '<p>Today is the day’s move of the stocks you hold directly in the sector; vs cost is their gain or loss against what you paid, counting only holdings with a cost basis. A fund spans many sectors and its move is not split between them, so funds get one row of their own.</p>'}] : []});"),
    # cards read at build time carry data-static: a live page marks them "Not live" during the session
    ('<section class="card" id="headlines-card" hidden>', '<section class="card" id="headlines-card" data-static hidden>'),
    ('<section class="card" id="movers-card">', '<section class="card" id="movers-card" data-live-card data-wide data-static="News">'),
    # cards that redraw on every poll carry data-live-card: a green Live chip and edge during the session
    ('<div class="card" id="accounts-card"><h2>', '<div class="card" id="accounts-card" data-live-card><h2>'),
    ('<div class="card" id="alloc-card"><h2>', '<div class="card" id="alloc-card" data-live-card><h2>'),
    ('<div class="card" id="sector-card"><h2>', '<div class="card" id="sector-card" data-live-card><h2>'),
    ('<section class="card" id="holdings-card"><h2>', '<section class="card" id="holdings-card" data-live-card data-wide><h2>'),
    ('<section class="card" id="events-card" hidden>', '<section class="card" id="events-card" data-static hidden>'),
    ('<section class="card" id="compare-card" hidden>', '<section class="card" id="compare-card" data-static hidden>'),
    ('<section data-help="none" id="flags-section">', '<section data-help="none" id="flags-section" data-static>'),
    # every page marks a card's kind: Headlines carry the amber news edge
    ('<section class="card" id="headlines-card" data-static hidden>',
     '<section class="card" id="headlines-card" data-edge="news" data-static hidden>'),
]


def _with_later_changes(page: str) -> str:
    for before, after in LATER_CHANGES:
        assert before in page, before
        page = page.replace(before, after)
    return page


def test_render_without_history_byte_identical(tmp_path) -> None:
    new = load_script(SCRIPT).build
    old = _old_build(tmp_path)
    # the live-pages split rewrote the page script into bind and draw parts; the markup is unchanged
    resplit = lambda page: page.replace(_old_build(tmp_path, PRE_LIVE).__globals__["SCRIPT"], new.__globals__["SCRIPT"])
    assert new(SNAP) == resplit(_with_later_changes(old(SNAP)))
    assert new(SNAP, None, None) == resplit(_with_later_changes(old(SNAP)))
    assert 'id="perf-card"' not in new(SNAP)   # the walkthrough may name it; the card is not there


def test_render_with_history_has_card_picker_ranges() -> None:
    html = load_script(SCRIPT).build(SNAP, None, _history())
    assert 'id="perf-card"' in html and 'id="perf-account"' in html and "Performance vs. the market" in html
    for r in ("1M", "3M", "YTD", "1Y", "All"):
        assert f"'{r}'" in html
    assert '"history":' in html


def test_history_flags_join_flags_section() -> None:
    html = load_script(SCRIPT).build(SNAP, None, _history())
    assert "SHORT_HISTORY" in html and "PROXY_PRICED" in html  # carried in the data
    assert "concat(hflags)" in html  # and merged into the list the Flags section draws


def test_build_rejects_malformed_history() -> None:
    from second_opinion.errors import InvalidInput
    with pytest.raises(InvalidInput):
        load_script(SCRIPT).build(SNAP, None, {"nope": 1})


def test_cli_history_flag(tmp_path, capsys) -> None:
    h = tmp_path / "history.json"
    h.write_text(json.dumps(_history()))
    out = tmp_path / "page.html"
    rc, res = run_json(load_script(SCRIPT), ["--in", str(PLUGIN_ROOT / "docs/samples/portfolio-brief.json"), "--history", str(h), "--out", str(out)], capsys)
    assert rc == 0 and 'id="perf-card"' in out.read_text()
    rc, res = run_json(load_script(SCRIPT), ["--in", str(PLUGIN_ROOT / "docs/samples/portfolio-brief.json"), "--history", str(tmp_path / "missing.json"), "--out", str(out)], capsys)
    assert rc == 2 and "history" in res["error"]


def _page_text(html: str, tmp_path, probe: str) -> dict:
    """Run the page, then probe(): JS returning a JSON-able value, written into a script tag the audit does not touch."""
    from page_dom import chrome_cmd
    import html as html_mod
    page = tmp_path / "probe.html"
    page.write_text('<!doctype html><html><head><meta charset="utf-8"></head><body>' + html +
                    f'<script>window.addEventListener("load",()=>{{const r=(()=>{{{probe}}})();const s=document.createElement("pre");s.id="probe";s.textContent=JSON.stringify(r);document.body.appendChild(s);}});</script></body></html>', encoding="utf-8")
    out = subprocess.run([*chrome_cmd(tmp_path, budget_ms=3000), "--window-size=1280,2000", "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=90)
    m = re.search(r'<pre id="probe">(.*?)</pre>', out.stdout, re.S)
    assert m, out.stderr[-500:]
    return json.loads(html_mod.unescape(m.group(1)))


@requires_chrome
def test_estimated_series_labelled(tmp_path) -> None:
    html = load_script(SCRIPT).build(SNAP, None, _history())
    r = _page_text(html, tmp_path, "return {opts:[...document.querySelectorAll('#perf-account option')].map(o=>[o.textContent,o.disabled,o.title]),"
                                   "note:document.getElementById('perf-note').textContent,summary:document.getElementById('perf-summary').textContent,"
                                   "pressed:[...document.querySelectorAll('#perf-ranges button')].map(b=>[b.dataset.range,b.disabled,b.getAttribute('aria-pressed')]),"
                                   "svg:!!document.querySelector('#perf-chart svg')}")
    assert any("estimated via VOO" in o[0] for o in r["opts"] if o[0].startswith("401(k)"))
    assert "estimated via VOO" in r["note"]  # the combined series includes the estimated account
    assert ["acct-x (left out)", True, "NO_HISTORY: run statement-import"] in r["opts"]
    assert r["svg"] and "pts vs. S&P 500" in r["summary"] and "Your portfolio +" in r["summary"] and "Nasdaq" in r["summary"] and "Dow" in r["summary"]
    assert ["1M", False, "true"] in r["pressed"]  # the chart opens on the last month


@requires_chrome
def test_short_data_disables_long_ranges_and_defaults_to_all_under_a_month(tmp_path) -> None:
    probe = "return [...document.querySelectorAll('#perf-ranges button')].map(b=>[b.dataset.range,b.disabled,b.getAttribute('aria-pressed')])"
    r = _page_text(load_script(SCRIPT).build(SNAP, None, _history(days=100, estimated=False)), tmp_path, probe)
    by = {k: (d, p) for k, d, p in r}
    assert by["1M"] == (False, "true") and by["1Y"][0] is True and by["3M"][0] is False
    r = _page_text(load_script(SCRIPT).build(SNAP, None, _history(days=20, estimated=False)), tmp_path, probe)
    by = {k: (d, p) for k, d, p in r}
    assert by["All"] == (False, "true") and by["1M"][0] is True


@requires_chrome
def test_disabled_ranges_look_disabled_and_say_why(tmp_path) -> None:
    hist = _history(days=100, estimated=False)
    html = load_script(SCRIPT).build(SNAP, None, hist)
    r = _page_text(html, tmp_path, "return [...document.querySelectorAll('#perf-ranges button')].map(b=>"
                                   "[b.dataset.range,b.disabled,b.title,getComputedStyle(b).opacity,getComputedStyle(b).cursor])")
    by = {k: rest for k, *rest in r}
    first = hist["series"][0]["points"][0][0]
    from datetime import date
    label = date.fromisoformat(first).strftime("%b %-d, %Y")
    assert by["1Y"][0] is True and by["1Y"][1] == f"History starts {label}"
    assert float(by["1Y"][2]) < 0.6 and by["1Y"][3] == "not-allowed"
    assert by["3M"][1] == "" and float(by["3M"][2]) == 1.0


# wraps FA.lines so a probe can read what was drawn: each line's name and [x, y] points
CAPTURE = "const cap=[]; const orig=FA.lines; FA.lines=(el,o)=>{cap.push(o); return orig(el,o);};"
REDRAW = "document.querySelector('#perf-ranges button[aria-pressed=true]').click();"  # the default range, drawn again under CAPTURE
ONE_YEAR = "[...document.querySelectorAll('#perf-ranges button')].find(b=>b.dataset.range==='1Y').click();"  # history.py's headline range
DRAWN = ("const o=cap[cap.length-1]; return {lines:o.series.map(l=>[l.name,l.points[0][1],l.points[l.points.length-1][1]]),"
         "note:document.getElementById('perf-note').textContent,sum:document.getElementById('perf-summary').textContent};")


@requires_chrome
def test_account_switch_rebases_to_zero(tmp_path) -> None:
    hist = _history()
    html = load_script(SCRIPT).build(SNAP, None, hist)
    r = _page_text(html, tmp_path, CAPTURE + "const s=document.getElementById('perf-account'); s.value='acct-a'; s.dispatchEvent(new Event('change'));" + ONE_YEAR +
                                   "const o=cap[cap.length-1]; return {lines:o.series.map(l=>[l.name,l.points[0][1]]),"
                                   "label:document.querySelector('#perf-chart .legend').textContent, sum:document.getElementById('perf-summary').textContent}")
    assert "Brokerage" in r["label"] and "S&P 500" in r["label"]
    assert [n for n, _ in r["lines"]] == ["Brokerage", "S&P 500", "Nasdaq", "Dow"]
    assert all(y == 0 for _, y in r["lines"])  # every line starts at 0% on the base day
    a = next(s for s in hist["series"] if s["key"] == "acct-a")
    h = load_script("portfolio-analysis/scripts/history.py")._headline(a["points"], hist["as_of"], hist["benchmarks"][0]["points"], False)
    assert f"Your portfolio +{h['portfolio_return'] * 100:.1f}%" in r["sum"]


def _weekdays(start: str, end: str, skip=()) -> list[str]:
    d, out = date.fromisoformat(start), []
    while d <= date.fromisoformat(end):
        if d.weekday() < 5 and d.isoformat() not in skip:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _custom(dates: list[str], idx, spy=None) -> dict:
    """A one-series history over ``dates`` with index values ``idx(date)``."""
    pts = [[d, idx(d), 1000.0] for d in dates]
    bench = [{"symbol": "SPY", "label": "S&P 500", "points": [[d, (spy or idx)(d)] for d in dates]}]
    return {"as_of": dates[-1], "series": [{"key": "combined", "label": "All accounts", "start": dates[0], "estimated": False,
            "accounts": ["a"], "points": pts}], "benchmarks": bench, "excluded": [], "flags": []}


@requires_chrome
def test_ytd_bases_on_last_close_of_prior_year(tmp_path) -> None:
    # the year's first trading day moves +10%; YTD must include it (base 2025-12-31), not start on it
    dates = _weekdays("2025-06-02", "2026-11-18", skip=("2026-01-01",))
    html = load_script(SCRIPT).build(SNAP, None, _custom(dates, lambda d: 1.0 if d < "2026" else 1.1 if d < "2026-11-18" else 1.21))
    r = _page_text(html, tmp_path, CAPTURE + "[...document.querySelectorAll('#perf-ranges button')].find(b=>b.dataset.range==='YTD').click();" + DRAWN)
    assert "Lines start at 0% on 2025-12-31" in r["note"]
    assert all(first == 0 for _, first, _ in r["lines"])
    assert r["lines"][0][2] == pytest.approx(0.21)
    assert "Your portfolio +21.0%" in r["sum"]


@requires_chrome
def test_range_switching_bases_on_last_point_on_or_before_start(tmp_path) -> None:
    dates = _weekdays("2025-06-02", "2026-11-18")
    hist = _custom(dates, lambda d: 1.0 + dates.index(d) * 0.001)
    html = load_script(SCRIPT).build(SNAP, None, hist)
    probe = CAPTURE + "const out={}; for (const r of ['1M','3M','1Y','All']) { [...document.querySelectorAll('#perf-ranges button')].find(b=>b.dataset.range===r).click();" \
        "const o=cap[cap.length-1]; out[r]=[document.getElementById('perf-note').textContent, o.series[0].points[0][1], o.series[0].points[o.series[0].points.length-1][1]]; } return out;"
    r = _page_text(html, tmp_path, probe)
    # 1M before 2026-11-18 is 2026-10-18, a Sunday: base is Friday 2026-10-16
    for rng, base in (("1M", "2026-10-16"), ("3M", "2026-08-18"), ("1Y", "2025-11-18"), ("All", "2025-06-02")):
        note, first, last = r[rng]
        assert f"on {base}." in note, (rng, note)
        b = 1.0 + dates.index(base) * 0.001
        assert first == 0 and last == pytest.approx((1.0 + (len(dates) - 1) * 0.001) / b - 1)


@requires_chrome
def test_month_end_ranges_clamp_to_shorter_months(tmp_path) -> None:
    dates = _weekdays("2025-12-01", "2026-03-31")
    html = load_script(SCRIPT).build(SNAP, None, _custom(dates, lambda d: 1.0))
    r = _page_text(html, tmp_path, CAPTURE + "[...document.querySelectorAll('#perf-ranges button')].find(b=>b.dataset.range==='1M').click();" + DRAWN)
    assert "on 2026-02-27." in r["note"]  # Mar 31 - 1M is Feb 28 (a Saturday), not Mar 3
    leap = [(date(2027, 1, 1) + timedelta(days=i)).isoformat() for i in range(425)]
    leap = leap[:leap.index("2028-02-29") + 1]
    html = load_script(SCRIPT).build(SNAP, None, _custom(leap, lambda d: 1.0))
    r = _page_text(html, tmp_path, CAPTURE + ONE_YEAR + DRAWN)
    assert "on 2027-02-28." in r["note"]  # Feb 29 - 1Y is Feb 28, not Mar 1


@requires_chrome
def test_one_year_summary_agrees_with_headline(tmp_path) -> None:
    history = load_script("portfolio-analysis/scripts/history.py")
    days = _weekdays("2025-06-02", "2026-11-18")
    prices = {"AAPL": [{"date": d, "close": 100 + i * 0.05, "adj_close": 100 + i * 0.05} for i, d in enumerate(days)],
              "SPY": [{"date": d, "close": 400 + i * 0.3, "adj_close": 400 + i * 0.3} for i, d in enumerate(days)]}
    txns = [{"date": days[0], "type": "DEPOSIT", "amount": 1000.0, "account_id": "a"},
            {"date": days[0], "type": "BUY", "symbol": "AAPL", "units": 10.0, "amount": -1000.0, "account_id": "a"}]
    hist = history.run_history({"as_of": days[-1], "accounts": [{"account_id": "a", "cash": 0.0, "positions": [{"symbol": "AAPL", "units": 10.0}]}],
                                "transactions": txns, "prices": prices, "benchmarks": ["SPY"]})
    h = next(s for s in hist["series"] if s["key"] == "combined")["headline"]
    assert h["range"] == "1Y"
    r = _page_text(load_script(SCRIPT).build(SNAP, None, hist), tmp_path, CAPTURE + ONE_YEAR + DRAWN)
    assert f"on {h['start']}." in r["note"]
    assert f"Your portfolio +{h['portfolio_return'] * 100:.1f}%" in r["sum"] and f"S&P 500 +{h['spy_return'] * 100:.1f}%" in r["sum"]
    assert r["lines"][0][2] == pytest.approx(h["portfolio_return"], abs=1e-6) and r["lines"][1][2] == pytest.approx(h["spy_return"], abs=1e-6)


@requires_chrome
def test_empty_history_renders_message_from_flags(tmp_path) -> None:
    html = load_script(SCRIPT).build(SNAP, None, _history(series=False))
    r = _page_text(html, tmp_path, "return {sub:document.getElementById('perf-sub').textContent,chart:document.getElementById('perf-chart').innerHTML,"
                                   "flags:document.getElementById('flags').textContent}")
    assert "the ledger has no transactions" in r["sub"] and "statement import" in r["sub"] and r["chart"] == ""
    assert "LEDGER_EMPTY" in r["flags"]


@requires_chrome
def test_page_with_history_passes_help_audit(tmp_path) -> None:
    from page_dom import assert_page_help
    a = audit_html(load_script(SCRIPT).build(SNAP, None, _history()), tmp_path)
    assert_page_help(a)
    assert any(c["h2"].startswith("Performance vs. the market") for c in a["cards"])


def test_change_cards_come_before_what_you_own() -> None:
    html = load_script(SCRIPT).build({**SNAP, "comparison": None}, None, _history())
    body = html
    # the chart beside Headlines and Accounts beside Upcoming events, so the first screen has no half-empty row
    order = ["tiles", "headlines-card", "perf-card", "accounts-card", "events-card", "movers-card", "alloc-card",
             "sector-card", "holdings-card", "compare-card", "flags-section"]
    at = [body.index(f'id="{i}"') for i in order]
    assert at == sorted(at), [order[i] for i in range(len(order)) if at[i] != sorted(at)[i]]


def _accounts_js(html: str) -> str:
    return html[html.index("// accounts"):html.index("// allocation")]


def test_accounts_card_leads_with_day_change() -> None:
    snap = json.loads(json.dumps(SNAP))
    snap["accounts"][0].update(day_change=-366.86, day_change_pct=-0.0024, day_change_estimated=True)
    html = load_script(SCRIPT).build(snap)
    assert "How each account moved today, with its value and share of the total." in html
    js = _accounts_js(html)
    assert "a.day_change" in js and "est." in js and "a.day_change_estimated" in js


def test_accounts_card_draws_the_day_move_as_diverging_bars() -> None:
    js = _accounts_js(load_script(SCRIPT).build(SNAP))
    assert "F.bars(g('accounts')" not in js  # the bar is the day's move, not the account's share
    assert "acct-bar" in js and "acct-axis" in js
    assert "var(--up)" in js and "var(--down)" in js  # colour says up or down, not which account
    assert 'class="acct-sub"' in js  # value and share sit under the name


def test_accounts_card_hides_empty_accounts_with_a_note() -> None:
    js = _accounts_js(load_script(SCRIPT).build(SNAP))
    assert "empty account" in js and "not shown" in js


def test_accounts_card_renders_an_old_snapshot_without_day_change() -> None:
    snap = json.loads(json.dumps(SNAP))
    for a in snap["accounts"]:
        for k in ("day_change", "day_change_pct", "day_change_estimated"):
            a.pop(k, None)
    html = load_script(SCRIPT).build(snap)
    js = _accounts_js(html)
    assert "F.isNum(a.day_change)" in js and "'—'" in js


def test_movers_mark_estimated_rows() -> None:
    html = load_script(SCRIPT).build(SNAP)
    js = html[html.index("// movers"):html.index("for (const n of items)")]
    assert "m.day_change_proxy" in js and "est." in js
    assert "(b.day_change || 0) - (a.day_change || 0)" in js
    assert "!m.day_change_proxy &&" in js  # no "no dated story" line under an estimated fund


def test_walkthrough_describes_movers_by_dollars() -> None:
    html = load_script(SCRIPT).build(SNAP)
    assert "biggest percentage changes" not in html
    assert "The holdings that moved your total most today, in dollars." in html

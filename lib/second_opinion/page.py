"""Self-contained interactive HTML pages for skill results.

A skill's ``render.py`` turns the JSON its main script printed into one HTML fragment that the
Artifact tool can publish (no ``<html>``/``<head>``/``<body>``: the host wraps it). Everything is
inline: theme tokens for light and dark, a small CSS system (stat tiles, sortable tables, chips,
bars, a tooltip) and a JS toolkit (``FA``) with number formatting, table sorting/filtering and
inline-SVG bar, donut, line/area/band charts and a heatmap. No external scripts or stylesheets.

Usage from a skill::

    from second_opinion import page
    html = page.render(title="Portfolio Snapshot", data=result, body=BODY_HTML, script=BUILD_JS)

``data`` is embedded as ``window.DATA``; ``script`` runs after the toolkit is defined and builds the
sections into the elements ``body`` declared. ``page.write(path, html)`` writes it.

Readers without finance vocabulary: ``GLOSSARY`` (below) is embedded as ``window.GLOSSARY``; a
renderer wraps jargon with ``FA.term("beta")`` (hover or tap shows the one-sentence explanation),
opens the page with ``FA.explain(el, html)`` ("What am I looking at?"), and can open detail panels
with ``FA.modal(html)``. Each card explains itself through ``FA.help(card, {lead, sections})``: one
ⓘ button in its h2 opening a modal with the lead, the sections (html or a ``render(el)`` diagram,
e.g. ``FA.flow`` / ``FA.readGrid``) and the card's glossary terms with links; a card without a spec
but with terms gets a terms-only button (``FA.armHelp``), and ``data-help="none"`` exempts one.
Teaching text belongs in a walkthrough rather than on the page: ``FA.intro(el, {lead, steps})``
puts one plain sentence and a "How to read this page" button at the top, and the button runs
``FA.tour(steps)`` -- one card per step, each outlining the section it explains. The headline analysis
card comes from ``summary_card``; its styles and its scroll-link handler live here.
"""

from __future__ import annotations

import html as html_mod
import json
from pathlib import Path


# One intro for every page's Flags section, so they all say what a flag is the same way.
FLAGS_INTRO = (
    '<p class="sub">Notes about the data behind this page: where a figure rests on an estimate, '
    "a default setting or missing data. They describe the numbers, not the investment.</p>"
)

# Plain-language glossary: term -> (one-sentence explanation, link to more). Keys are lower-case.
# Renderers call FA.term("beta") to mark a word; the page shows the explanation on hover/tap and lists it
# with its link in the card's help modal.
GLOSSARY: dict[str, tuple[str, str]] = {
    "volatility": ("How much the value swings from day to day, annualized; higher means bumpier.", "https://www.investopedia.com/terms/v/volatility.asp"),
    "beta": ("How much the portfolio tends to move when the market moves 1%; 0.5 means about half as much.", "https://www.investopedia.com/terms/b/beta.asp"),
    "max drawdown": ("The largest peak-to-trough fall in value over the period shown.", "https://www.investopedia.com/terms/m/maximum-drawdown-mdd.asp"),
    "drawdown": ("How far value sits below its previous high.", "https://www.investopedia.com/terms/d/drawdown.asp"),
    "var": ("Value at risk: the one-day loss you would expect to exceed only rarely (for 95%, about one day in twenty).", "https://www.investopedia.com/terms/v/var.asp"),
    "cvar": ("Conditional VaR: the average loss on the worst days beyond the VaR threshold.", "https://www.investopedia.com/terms/c/conditional_value_at_risk.asp"),
    "sharpe ratio": ("Return earned per unit of volatility; higher means more reward for the risk taken.", "https://www.investopedia.com/terms/s/sharperatio.asp"),
    "sortino ratio": ("Like the Sharpe ratio but only counts downside swings as risk.", "https://www.investopedia.com/terms/s/sortinoratio.asp"),
    "correlation": ("How closely two holdings move together, from -1 (opposite) to +1 (in lockstep); low correlation is what diversification relies on.", "https://www.investopedia.com/terms/c/correlation.asp"),
    "diversification ratio": ("Weighted average of the holdings' volatilities divided by the portfolio's; above 1 means the mix is smoother than its parts.", "https://www.investopedia.com/terms/d/diversification.asp"),
    "risk contribution": ("The share of total portfolio volatility that comes from each holding, counting how it co-moves with the rest.", "https://www.investopedia.com/terms/r/riskmanagement.asp"),
    "factor exposure": ("How much the portfolio moves with broad market styles (size, value, momentum, rates), measured against proxy ETFs.", "https://www.investopedia.com/terms/f/factor-investing.asp"),
    "explained variance": ("How much of the portfolio's movement a factor accounts for, from 0% to 100%.", "https://www.investopedia.com/terms/r/r-squared.asp"),
    "liquidity": ("How easily a position can be sold without moving the price; compared here with typical daily dollar volume.", "https://www.investopedia.com/terms/l/liquidity.asp"),
    "stress test": ("What the portfolio would have lost if a past crash repeated with today's holdings.", "https://www.investopedia.com/terms/s/stresstesting.asp"),
    "hhi": ("Herfindahl index: a concentration score from 0 (spread evenly) to 1 (everything in one position).", "https://www.investopedia.com/terms/h/hhi.asp"),
    "concentration": ("How much of the total sits in a few positions.", "https://www.investopedia.com/terms/c/concentrationrisk.asp"),
    "allocation": ("The split of the portfolio across asset types such as stocks, bonds and cash.", "https://www.investopedia.com/terms/a/assetallocation.asp"),
    "sector": ("The part of the economy a company operates in, such as technology or energy.", "https://www.investopedia.com/terms/s/sector.asp"),
    "look-through": ("Counting a fund's underlying holdings as if you held them directly, so a total-market ETF adds to every sector it owns.", "https://www.investopedia.com/terms/l/look-through-earnings.asp"),
    "unrealized p&l": ("Paper gain or loss on holdings you still own, versus what you paid.", "https://www.investopedia.com/terms/u/unrealizedgain.asp"),
    "cost basis": ("What you paid for a holding, used to work out gains and taxes.", "https://www.investopedia.com/terms/c/costbasis.asp"),
    "headline": ("A one-line finding from another Second Opinion skill (watchlist, market, filings, tax, debt and so on), ranked alert, notice or info; NEW means it was not in the last brief.", "https://www.investopedia.com/terms/f/financial-plan.asp"),
    "coverage": ("Which skills contributed to this brief, which were skipped because they are not set up, and which failed.", "https://www.investopedia.com/terms/f/financial-plan.asp"),
    "drift": ("How far an allocation has moved away from its target weight.", "https://www.investopedia.com/terms/p/portfolio-drift.asp"),
    "rebalancing band": ("The tolerance around a target weight; outside it, a trade is flagged.", "https://www.investopedia.com/terms/r/rebalancing.asp"),
    "turnover": ("The share of the portfolio bought or sold to carry out a plan.", "https://www.investopedia.com/terms/t/turnover.asp"),
    "dividend yield": ("Annual dividends divided by the current price.", "https://www.investopedia.com/terms/d/dividendyield.asp"),
    "yield on cost": ("Annual dividends divided by what you paid, rather than today's price.", "https://www.investopedia.com/terms/y/yield-on-cost.asp"),
    "payout ratio": ("The share of earnings paid out as dividends; very high ratios leave less room to keep paying.", "https://www.investopedia.com/terms/p/payoutratio.asp"),
    "ex-dividend date": ("You must own the shares before this date to receive the next dividend.", "https://www.investopedia.com/terms/e/ex-dividend.asp"),
    "trailing 12 months": ("Totals over the last twelve months, whatever the calendar year.", "https://www.investopedia.com/terms/t/ttm.asp"),
    "wash sale": ("Selling at a loss and buying the same thing within 30 days; the tax loss is disallowed.", "https://www.investopedia.com/terms/w/washsalerule.asp"),
    "long-term gain": ("A gain on something held more than a year, taxed at lower rates than short-term.", "https://www.investopedia.com/terms/l/long-term_capital_gain_loss.asp"),
    "tax-loss harvesting": ("Selling losers to offset gains and cut this year's tax bill.", "https://www.investopedia.com/terms/t/taxgainlossharvesting.asp"),
    "loss carryforward": ("Losses beyond what can be used this year, carried into future years.", "https://www.investopedia.com/terms/t/tax-loss-carryforward.asp"),
    "tax lot": ("One batch of shares bought at one time and price; which lots you sell changes the tax.", "https://www.investopedia.com/terms/t/taxlotaccounting.asp"),
    "fifo": ("First in, first out: the oldest shares are treated as sold first.", "https://www.investopedia.com/terms/f/fifo.asp"),
    "monte carlo": ("Thousands of simulated futures with random market returns, to show a range of outcomes rather than one number.", "https://www.investopedia.com/terms/m/montecarlosimulation.asp"),
    "success odds": ("The share of simulated futures in which the money lasts the whole plan.", "https://www.investopedia.com/terms/m/montecarlosimulation.asp"),
    "sustainable withdrawal rate": ("The yearly share of savings you can spend with a good chance of not running out.", "https://www.investopedia.com/terms/f/four-percent-rule.asp"),
    "nest egg": ("The savings needed at retirement to fund the planned spending.", "https://www.investopedia.com/terms/n/nestegg.asp"),
    "percentile": ("Where an outcome ranks: the 10th percentile is worse than 90% of simulations.", "https://www.investopedia.com/terms/p/percentile.asp"),
    "amortization": ("How each loan payment splits between interest and paying down the balance over time.", "https://www.investopedia.com/terms/a/amortization.asp"),
    "piti": ("Principal, interest, taxes and insurance: the full monthly housing payment.", "https://www.investopedia.com/terms/p/piti.asp"),
    "noi": ("Net operating income: rent minus operating costs, before the mortgage.", "https://www.investopedia.com/terms/n/noi.asp"),
    "cap rate": ("Net operating income divided by the property price; a yield-like measure for property.", "https://www.investopedia.com/terms/c/capitalizationrate.asp"),
    "dscr": ("Debt service coverage: operating income divided by loan payments; below 1.2 lenders get nervous.", "https://www.investopedia.com/terms/d/dscr.asp"),
    "irr": ("Internal rate of return: the annual return that accounts for when each cash flow happens.", "https://www.investopedia.com/terms/i/irr.asp"),
    "cash-on-cash return": ("Yearly cash flow divided by the cash you put in.", "https://www.investopedia.com/terms/c/cashoncashreturn.asp"),
    "ffo": ("Funds from operations: a REIT's earnings with property depreciation added back.", "https://www.investopedia.com/terms/f/fundsfromoperation.asp"),
    "affo": ("Adjusted FFO: FFO minus the upkeep spending needed to maintain the properties.", "https://www.investopedia.com/terms/a/affo.asp"),
    "nav": ("Net asset value: what the assets are worth minus debts, per share.", "https://www.investopedia.com/terms/n/nav.asp"),
    "reit": ("A company that owns income-producing property and pays most of its income out as dividends.", "https://www.investopedia.com/terms/r/reit.asp"),
    "savings rate": ("The share of income not spent.", "https://www.investopedia.com/terms/s/savings-rate.asp"),
    "recurring charge": ("A payment that repeats on a schedule, such as a subscription.", "https://www.investopedia.com/terms/s/subscription-business-model.asp"),
    "apr": ("Annual percentage rate: the yearly cost of borrowing, including fees.", "https://www.investopedia.com/terms/a/apr.asp"),
    "utilization": ("Card balance divided by the credit limit; high utilization weighs on credit scores.", "https://www.investopedia.com/terms/c/credit-utilization-rate.asp"),
    "minimum payment": ("The smallest amount due to keep the account in good standing; paying only this keeps interest running.", "https://www.investopedia.com/terms/m/minimum-monthly-payment.asp"),
    "revolving debt": ("Debt you can draw and repay repeatedly, such as credit cards.", "https://www.investopedia.com/terms/r/revolvingcredit.asp"),
    "installment debt": ("A loan repaid in fixed payments over a set term, such as a car loan.", "https://www.investopedia.com/terms/i/installmentdebt.asp"),
    "round trip": ("A buy and its matching sell, treated as one trade.", "https://www.investopedia.com/terms/r/roundtriptrading.asp"),
    "win rate": ("The share of closed trades that made money.", "https://www.investopedia.com/terms/w/win-loss-ratio.asp"),
    "disposition effect": ("The tendency to sell winners too early and hold losers too long.", "https://www.investopedia.com/terms/d/disposition.asp"),
    "buy-and-hold counterfactual": ("What the position would be worth today had it not been sold.", "https://www.investopedia.com/terms/b/buyandhold.asp"),
    "drift after sale": ("How the price moved in the weeks after you sold; a rise means the sale was early.", "https://www.investopedia.com/terms/o/opportunitycost.asp"),
    "moving average": ("The average price over the last N days; the 50- and 200-day lines are common trend markers.", "https://www.investopedia.com/terms/m/movingaverage.asp"),
    "momentum": ("Recent price trend; here the return over the past year excluding the latest month.", "https://www.investopedia.com/terms/m/momentum.asp"),
    "atr": ("Average true range: the typical size of a day's price move.", "https://www.investopedia.com/terms/a/atr.asp"),
    "relative volume": ("Today's trading volume compared with the recent average.", "https://www.investopedia.com/terms/v/volume.asp"),
    "support and resistance": ("Price levels where falls have tended to stop (support) or rises to stall (resistance).", "https://www.investopedia.com/trading/support-and-resistance-basics/"),
    "52-week high": ("The highest price in the past year.", "https://www.investopedia.com/terms/1/52weekhighlow.asp"),
    "implied volatility": ("The size of price move the options market is pricing in.", "https://www.investopedia.com/terms/i/iv.asp"),
    "expected move": ("The range the options market implies the price will stay within by expiry, about two thirds of the time.", "https://www.investopedia.com/terms/e/expected-move.asp"),
    "term structure": ("How implied volatility differs across expiry dates.", "https://www.investopedia.com/terms/t/termstructure.asp"),
    "delta": ("How much an option's price changes when the stock moves $1.", "https://www.investopedia.com/terms/d/delta.asp"),
    "gamma": ("How fast delta itself changes as the stock moves.", "https://www.investopedia.com/terms/g/gamma.asp"),
    "theta": ("How much an option loses per day from time passing.", "https://www.investopedia.com/terms/t/theta.asp"),
    "vega": ("How much an option's price changes when implied volatility moves one point.", "https://www.investopedia.com/terms/v/vega.asp"),
    "open interest": ("The number of option contracts currently outstanding.", "https://www.investopedia.com/terms/o/openinterest.asp"),
    "max pain": ("The strike where the most options expire worthless, sometimes a magnet near expiry.", "https://www.investopedia.com/terms/m/maxpain.asp"),
    "breakeven": ("The price at expiry where the position neither makes nor loses money.", "https://www.investopedia.com/terms/b/breakevenpoint.asp"),
    "assignment": ("Being required to buy or sell the shares because an option you sold was exercised.", "https://www.investopedia.com/terms/a/assignment.asp"),
    "dcf": ("Discounted cash flow: today's value of the cash a business is expected to produce.", "https://www.investopedia.com/terms/d/dcf.asp"),
    "wacc": ("The blended cost of a company's debt and equity, used as the discount rate.", "https://www.investopedia.com/terms/w/wacc.asp"),
    "terminal value": ("The value of all cash flows beyond the forecast years; often most of a DCF.", "https://www.investopedia.com/terms/t/terminalvalue.asp"),
    "terminal growth": ("The steady growth rate assumed forever after the forecast years.", "https://www.investopedia.com/terms/t/terminalvalue.asp"),
    "graham number": ("A ceiling price from earnings and book value, from Benjamin Graham's defensive-investor rules.", "https://www.investopedia.com/terms/g/graham-number.asp"),
    "owner earnings": ("Warren Buffett's cash-earnings measure: profit plus depreciation minus the spending needed to maintain the business.", "https://www.investopedia.com/terms/o/owner-earnings-run-rate.asp"),
    "margin of safety": ("How far the price sits below an estimate of value; the cushion against being wrong.", "https://www.investopedia.com/terms/m/marginofsafety.asp"),
    "p/e": ("Price divided by earnings per share; how many years of profit you pay for.", "https://www.investopedia.com/terms/p/price-earningsratio.asp"),
    "p/b": ("Price divided by book value per share.", "https://www.investopedia.com/terms/p/price-to-bookratio.asp"),
    "ev/ebitda": ("Enterprise value divided by operating cash profit, a debt-aware price multiple.", "https://www.investopedia.com/terms/e/ev-ebitda.asp"),
    "ddm": ("Dividend discount model: value from the dividends expected in future.", "https://www.investopedia.com/terms/d/ddm.asp"),
    "roe": ("Return on equity: profit divided by shareholders' equity.", "https://www.investopedia.com/terms/r/returnonequity.asp"),
    "free cash flow": ("Cash from operations minus capital spending; what is left to pay owners.", "https://www.investopedia.com/terms/f/freecashflow.asp"),
    "net current asset value": ("Current assets minus all liabilities; Graham's liquidation floor.", "https://www.investopedia.com/terms/n/ncavps.asp"),
    "bonds": ("Loans to governments or companies that pay interest; steadier than stocks, sensitive to interest rates.", "https://www.investopedia.com/terms/b/bond.asp"),
    "etf": ("Exchange-traded fund: a basket of holdings that trades like a single stock.", "https://www.investopedia.com/terms/e/etf.asp"),
    "money market fund": ("A cash-like fund holding very short-term debt.", "https://www.investopedia.com/terms/m/money-marketfund.asp"),
    "margin": ("Borrowing from the broker against your holdings; a negative cash balance is a margin loan.", "https://www.investopedia.com/terms/m/margin.asp"),
}

CSS = """
:root{color-scheme:light;
 --page:#f7f7f5;--surface:#fdfdfc;--ink:#111110;--ink2:#4f4e4a;--muted:#86847e;--grid:#e3e2dc;--ring:rgba(17,17,16,.10);
 --s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#e87ba4;--s6:#008300;--s7:#4a3aa7;--s8:#e34948;
 --up:#006300;--down:#d03b3b;--warn:#8a5a00;--tip:#fdfdfc}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){color-scheme:dark;
 --page:#0e0e0d;--surface:#1a1a19;--ink:#f4f4f1;--ink2:#c3c2b7;--muted:#8b8a84;--grid:#2c2c2a;--ring:rgba(255,255,255,.10);
 --s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#0ca30c;--s7:#9085e9;--s8:#e66767;
 --up:#0ca30c;--down:#e66767;--warn:#e0a020;--tip:#1a1a19}}
:root[data-theme="dark"]{color-scheme:dark;
 --page:#0e0e0d;--surface:#1a1a19;--ink:#f4f4f1;--ink2:#c3c2b7;--muted:#8b8a84;--grid:#2c2c2a;--ring:rgba(255,255,255,.10);
 --s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#0ca30c;--s7:#9085e9;--s8:#e66767;
 --up:#0ca30c;--down:#e66767;--warn:#e0a020;--tip:#1a1a19}
body{background:var(--page);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;
 padding-block:24px 48px;padding-inline:clamp(16px,4vw,44px);max-width:1120px;margin-inline:auto}
[hidden]{display:none!important}
h1{font-size:24px;font-weight:650;letter-spacing:-.01em;margin:0 0 2px;text-wrap:balance}
h2{font-size:15px;font-weight:600;margin:0 0 8px}
.sub{color:var(--ink2);margin:0 0 20px;font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:24px}
.tile{background:var(--surface);border:1px solid var(--ring);border-radius:6px;padding:12px 14px}
.tile .k{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.tile .v{font-size:22px;font-weight:600;margin-top:4px;font-variant-numeric:tabular-nums}
.tile .d{font-size:12px;color:var(--ink2)}
.pos{color:var(--up)}.neg{color:var(--down)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;margin-bottom:24px}
/* a pair of cards shares a row; when one is hidden, the other takes the whole row */
.pair>section{margin-bottom:0}.pair>[hidden]+.card:last-child,.pair>.card:first-child:has(+[hidden]:last-child){grid-column:1/-1}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:6px;padding:14px 16px;position:relative}
section{margin-bottom:24px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px}
.controls input,.controls select{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--grid);border-radius:5px;padding:5px 8px}
.controls input:focus,.controls select:focus,button:focus-visible,th:focus-visible{outline:2px solid var(--s1);outline-offset:1px}
.chip{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--grid);border-radius:999px;padding:3px 10px;font-size:12px;color:var(--ink2);background:var(--surface);cursor:pointer}
.chip[aria-pressed="true"]{border-color:var(--s1);color:var(--ink)}
.twrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:6px 8px;border-bottom:1px solid var(--grid);white-space:nowrap}
th:first-child,td:first-child,th.l,td.l{text-align:left}
th{color:var(--muted);font-weight:500;font-size:11px;letter-spacing:.05em;text-transform:uppercase;cursor:pointer;user-select:none}
th[aria-sort="ascending"]::after{content:" \\2191"}th[aria-sort="descending"]::after{content:" \\2193"}
tbody tr:hover{background:color-mix(in srgb,var(--s1) 6%,transparent)}
.bar{display:grid;grid-template-columns:minmax(90px,1fr) 4fr auto;gap:10px;align-items:center;font-size:13px;padding:3px 0}
.bar .track{height:12px;background:var(--grid);border-radius:3px;overflow:hidden}
.bar .fill{height:100%;border-radius:3px}
.bar .n{color:var(--ink2);font-variant-numeric:tabular-nums;min-width:60px;text-align:right}
.legend{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;color:var(--ink2);margin-top:8px}
.legend span{display:inline-flex;align-items:center;gap:6px}.legend i{width:10px;height:10px;border-radius:2px;display:inline-block}
svg{display:block;max-width:100%;height:auto;overflow:visible}
.tip{position:fixed;pointer-events:none;background:var(--tip);border:1px solid var(--ring);border-radius:5px;padding:6px 9px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.14);display:none;z-index:9;white-space:nowrap}
.news{list-style:none;padding:0 0 6px 0;margin:0 0 4px 0;font-size:12.5px}
.news li{padding:2px 0 2px 12px;border-left:2px solid var(--grid);margin-left:4px}
.news a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--grid)}
table.heat th,table.heat td{padding:4px 6px;font-size:12px}
table.heat td{color:var(--ink)}
.flow{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:8px 0}
.flow .box{display:flex;flex-direction:column;border:1px solid var(--grid);border-radius:5px;padding:5px 9px;min-width:0}
.flow .box .k{font-size:11px;color:var(--muted)}.flow .box .v{font-weight:600;font-variant-numeric:tabular-nums;color:var(--ink)}
.flow .box.last{border-color:var(--s1);background:color-mix(in srgb,var(--s1) 10%,transparent)}
.flow .op{color:var(--muted);font-weight:600}
table.heat td.base{outline:2px solid var(--ink);outline-offset:-2px;font-weight:700}
table.heat.mini{width:auto}table.heat.mini td{width:44px}
.readgrid-cap{margin:0 0 6px;font-size:12.5px;color:var(--ink2)}
.readgrid-notes{margin:8px 0 0;padding-left:18px;font-size:12.5px;color:var(--ink2)}
.tip .r{display:flex;justify-content:space-between;gap:12px}
.term{border-bottom:1px dotted var(--muted);cursor:help}
.card-help{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;margin-left:8px;border-radius:50%;border:1px solid var(--muted);background:none;color:var(--muted);font:inherit;font-size:12px;line-height:1;cursor:pointer;vertical-align:middle;padding:0}
.card-help:hover{color:var(--ink);border-color:var(--ink)}
.modal .help-lead{font-size:14px;color:var(--ink);margin:6px 0 12px}
.modal .help-sec{margin:12px 0}.modal .help-sec h4,.modal .help-terms h4{font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);margin:0 0 6px;font-weight:600}
.modal .help-sec p{margin:6px 0;color:var(--ink2);font-size:13px}
.modal .help-terms ul{list-style:none;padding:0;margin:0;font-size:13px;color:var(--ink2)}.modal .help-terms li{padding:4px 0;border-top:1px solid var(--grid)}
.modal .help-terms b{color:var(--ink);font-weight:600}.modal .help-terms a{color:var(--s1);white-space:nowrap}
.explain{background:var(--surface);border:1px solid var(--ring);border-left:3px solid var(--s1);border-radius:0 6px 6px 0;padding:10px 14px;margin:0 0 20px;font-size:13px;max-width:78ch}
.explain summary{font-weight:600;color:var(--ink)}
.explain p{margin:8px 0 0;color:var(--ink2)}
.tip.wide{white-space:normal;max-width:320px}
.overlay{position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;align-items:flex-start;justify-content:center;padding:6vh 16px;z-index:20;overflow:auto}
.modal{background:var(--surface);color:var(--ink);border:1px solid var(--ring);border-radius:8px;max-width:760px;width:100%;padding:18px 20px;box-shadow:0 12px 40px rgba(0,0,0,.3);position:relative}
.modal .x{position:absolute;top:8px;right:10px;font:inherit;background:none;border:0;color:var(--muted);font-size:20px;cursor:pointer;line-height:1}
.modal h3{margin:0 24px 4px 0;font-size:18px}
.modal .kv{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;font-size:13px;margin:10px 0}
.modal .kv dt{color:var(--muted)}.modal .kv dd{margin:0}
.clickable{cursor:pointer}
.flags{list-style:none;padding:0;margin:0}
.flags li{padding:6px 10px;border-left:3px solid var(--warn);background:var(--surface);border-radius:0 4px 4px 0;margin-bottom:6px;font-size:13px}
.flags li b{font-weight:600;margin-right:6px}
.hl{list-style:none;padding:0;margin:0}
.hl li{display:flex;gap:10px;align-items:flex-start;padding:7px 10px;border-radius:4px;margin-bottom:4px;background:var(--surface);border:1px solid var(--grid)}
.hl .dot{width:9px;height:9px;border-radius:50%;margin-top:6px;flex:none}
.sev-alert .dot{background:var(--down)}.sev-notice .dot{background:var(--warn)}.sev-info .dot{background:var(--s1)}
.hl .body{flex:1;min-width:0}.hl .t{font-weight:500}.hl .d{color:var(--ink2);font-size:12px;margin-top:2px}
.pill{display:inline-block;border-radius:999px;padding:1px 7px;font-size:10px;letter-spacing:.06em;text-transform:uppercase;margin-left:6px;vertical-align:middle}
.pill-new{background:var(--down);color:#fff}.pill-lead{margin-left:0;margin-right:6px}.pill-skill{border:1px solid var(--grid);color:var(--muted)}
.cov{font-size:12px;color:var(--ink2)}.cov table{width:100%;font-size:12px}.cov .ok{color:var(--up)}.cov .skipped{color:var(--muted)}.cov .failed{color:var(--down)}
.hl-totals{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
.hl-totals .tot{display:inline-flex;align-items:center;gap:6px}
.hl li.toggle{cursor:pointer}.hl li.toggle:focus-visible{outline:2px solid var(--s1);outline-offset:2px}
.hl li .more{margin-top:2px}
#hl-more{margin:6px 0 10px}
.hl .why{font-style:italic;color:var(--ink2);font-size:12px}
.hl .answer{font-size:13px;margin-top:2px}
.hl-link{margin-left:8px;font-size:12px;white-space:nowrap}
.muted{color:var(--muted)}
.note{color:var(--muted);font-size:12px;margin-top:12px;max-width:70ch}
details summary{cursor:pointer;color:var(--ink2);font-size:13px}
.intro{display:flex;gap:12px 16px;align-items:center;flex-wrap:wrap;margin:0 0 20px}
.intro p{margin:0;color:var(--ink2);font-size:14px;max-width:72ch;flex:1 1 320px}
.btn{font:inherit;font-size:13px;border:1px solid var(--s1);color:var(--ink);background:var(--surface);border-radius:999px;padding:5px 14px;cursor:pointer;white-space:nowrap}
.btn:hover{background:color-mix(in srgb,var(--s1) 10%,var(--surface))}
.btn.quiet{border-color:var(--grid);color:var(--ink2)}
.tour-card{position:fixed;right:16px;bottom:16px;width:min(400px,calc(100vw - 32px));background:var(--surface);color:var(--ink);border:1px solid var(--ring);border-top:3px solid var(--s1);border-radius:8px;padding:14px 16px;box-shadow:0 12px 40px rgba(0,0,0,.28);z-index:30;font-size:13.5px}
.tour-card .step{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tour-card h3{margin:2px 24px 6px 0;font-size:16px}
.tour-card p{margin:6px 0 0;color:var(--ink2)}
.tour-card .x{position:absolute;top:6px;right:8px;font:inherit;background:none;border:0;color:var(--muted);font-size:20px;cursor:pointer;line-height:1}
.tour-card .nav{display:flex;justify-content:space-between;align-items:center;margin-top:14px;gap:8px}
.tour-on{outline:3px solid var(--s1);outline-offset:4px;border-radius:6px}
.summary-card{margin-bottom:16px}
/* the kind of card, on every page: blue for Claude's written reading, amber for headlines and news */
.edge-analysis{box-shadow:inset 3px 0 0 var(--s1)}.edge-news{box-shadow:inset 3px 0 0 var(--warn)}
.summary-card p{margin:0 0 8px;max-width:80ch;color:var(--ink2)}
.summary-card .summary-head{font-size:16px;font-weight:600;line-height:1.3;color:var(--ink)}
.summary-label{display:block;margin-bottom:2px;font-size:11px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--muted)}
.summary-link{color:var(--s1);text-decoration:underline;cursor:pointer}
.summary-fold summary{cursor:pointer;color:var(--s1);font-size:13px;font-weight:600}
.summary-fold p{margin:6px 0 0}
@media (prefers-reduced-motion:no-preference){.bar .fill{transition:width .25s}}
"""

JS = r"""
const FA = (() => {
  const S = ['var(--s1)','var(--s2)','var(--s3)','var(--s4)','var(--s5)','var(--s6)','var(--s7)','var(--s8)'];
  const isNum = v => typeof v === 'number' && Number.isFinite(v);
  const money = (v, dp = 2) => isNum(v) ? (v < 0 ? '-' : '') + '$' + Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp}) : '—';
  const moneyS = v => isNum(v) ? (v > 0 ? '+' : v < 0 ? '-' : '') + '$' + Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) : '—';
  // compact money for axes, tiles and large totals: $335.5B, -$1.4M, $820k, $95
  const moneyC = v => { if (!isNum(v)) return '—'; const a = Math.abs(v), sg = v < 0 ? '-' : '';
    if (a >= 1e12) return sg + '$' + (a / 1e12).toFixed(1).replace(/\.0$/, '') + 'T';
    if (a >= 1e9) return sg + '$' + (a / 1e9).toFixed(1).replace(/\.0$/, '') + 'B';
    if (a >= 1e6) return sg + '$' + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(/\.0$/, '') + 'M';
    if (a >= 1e3) return sg + '$' + (a / 1e3).toFixed(a >= 1e4 ? 0 : 1).replace(/\.0$/, '') + 'k';
    return sg + '$' + a.toFixed(0); };
  // round-number axis ticks covering [lo, hi]: the step (1, 2, 2.5 or 5 x 10^k) giving 4-8 ticks that wastes the least range
  const niceTicks = (lo, hi) => { if (!(hi > lo)) return [lo]; const mag = Math.pow(10, Math.floor(Math.log10((hi - lo) / 5))); let best = null;
    for (const m of [0.1, 1, 10]) for (const f of [1, 2, 2.5, 5]) { const step = f * m * mag; const a = Math.floor(lo / step + 1e-9) * step, b = Math.ceil(hi / step - 1e-9) * step;
      const count = Math.round((b - a) / step) + 1; if (count < 4 || count > 8) continue; const waste = (b - a) / (hi - lo) + count * 0.05;
      if (!best || waste < best.waste) best = {a, step, count, waste}; }
    if (!best) return [lo, hi]; const out = []; for (let k = 0; k < best.count; k++) { const t = best.a + k * best.step; out.push(Math.abs(t) < best.step * 1e-9 ? 0 : +t.toPrecision(12)); } return out; };
  // log-axis ticks covering [lo, hi] (both > 0): round mantissas (1, 2, 3, 5 ... x 10^k), the sparsest set giving
  // 4-8 ticks; null when none does (a narrow range), where the caller falls back to evenly spaced niceTicks
  const logTicks = (lo, hi) => { if (!(lo > 0 && hi > lo)) return null;
    for (const set of [[1], [1, 2, 5], [1, 2, 3, 5], [1, 1.5, 2, 3, 5, 7], [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9]]) { const out = [];
      for (let k = Math.floor(Math.log10(lo)); k <= Math.ceil(Math.log10(hi)); k++) for (const f of set) { const t = +(f * Math.pow(10, k)).toPrecision(12); if (t >= lo && t <= hi) out.push(t); }
      if (out.length >= 4 && out.length <= 8) return out; }
    return null; };
  const pct = (v, dp = 1, sign = false) => isNum(v) ? ((sign && v > 0) ? '+' : '') + (100 * v).toFixed(dp) + '%' : '—';
  const num = (v, dp = 2) => isNum(v) ? v.toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp}) : '—';
  const cls = v => isNum(v) ? (v > 0 ? 'pos' : v < 0 ? 'neg' : '') : '';
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const el = (tag, attrs = {}, html = '') => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.innerHTML = html; return e; };
  // tooltip
  let tipEl;
  const tip = { show(ev, html) { if (!tipEl) { tipEl = el('div', {class: 'tip'}); document.body.appendChild(tipEl); } tipEl.innerHTML = html; tipEl.style.display = 'block'; this.move(ev); },
                // right of the cursor, or left of it when that would run past the edge; the width leaves out the scrollbar
                move(ev) { if (!tipEl) return; const vw = document.documentElement.clientWidth || window.innerWidth, w = tipEl.offsetWidth, x = ev.clientX + 14 + w > vw - 8 ? ev.clientX - 14 - w : ev.clientX + 14;
                  tipEl.style.left = Math.max(8, x) + 'px'; tipEl.style.top = (ev.clientY + 12) + 'px'; },
                hide() { if (tipEl) tipEl.style.display = 'none'; } };
  const bindTip = (node, html) => { node.addEventListener('mousemove', ev => tip.show(ev, typeof html === 'function' ? html() : html)); node.addEventListener('mouseleave', () => tip.hide()); };
  // horizontal bar list: rows = [{label, value, share (0..1), color, tip}]
  const bars = (root, rows) => {
    root.innerHTML = '';
    const max = Math.max(...rows.map(r => Math.abs(r.share || 0)), 1e-9);
    for (const r of rows) {
      const row = el('div', {class: 'bar'});
      row.appendChild(el('span', {class: 'l'}, esc(r.label)));
      const track = el('div', {class: 'track'});
      const fill = el('div', {class: 'fill'}); fill.style.width = (100 * Math.abs(r.share || 0) / max) + '%'; fill.style.background = r.color || S[0];
      track.appendChild(fill); row.appendChild(track);
      row.appendChild(el('span', {class: 'n'}, esc(r.text ?? pct(r.share))));
      if (r.tip) bindTip(row, r.tip);
      root.appendChild(row);
    }
  };
  // donut: parts = [{label, value, color}]; fmt writes a part's value in its tooltip
  const donut = (root, parts, centerLabel, fmt = v => money(v, 0)) => {
    const total = parts.reduce((a, p) => a + (p.value || 0), 0) || 1;
    const R = 60, r = 38, cx = 80, cy = 80; let a0 = -Math.PI / 2; let svg = `<svg viewBox="0 0 160 160" width="160" height="160" role="img" aria-label="${esc(centerLabel)}">`;
    parts.forEach((p, i) => { const a1 = a0 + 2 * Math.PI * (p.value || 0) / total; const big = a1 - a0 > Math.PI ? 1 : 0;
      const x0 = cx + R * Math.cos(a0), y0 = cy + R * Math.sin(a0), x1 = cx + R * Math.cos(a1), y1 = cy + R * Math.sin(a1);
      const xi0 = cx + r * Math.cos(a1), yi0 = cy + r * Math.sin(a1), xi1 = cx + r * Math.cos(a0), yi1 = cy + r * Math.sin(a0);
      svg += `<path data-i="${i}" d="M${x0.toFixed(2)} ${y0.toFixed(2)} A${R} ${R} 0 ${big} 1 ${x1.toFixed(2)} ${y1.toFixed(2)} L${xi0.toFixed(2)} ${yi0.toFixed(2)} A${r} ${r} 0 ${big} 0 ${xi1.toFixed(2)} ${yi1.toFixed(2)} Z" fill="${p.color || S[i % 8]}" stroke="var(--surface)" stroke-width="2"/>`; a0 = a1; });
    svg += `<text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="12" fill="var(--ink2)">${esc(centerLabel)}</text></svg>`;
    root.innerHTML = svg;
    root.querySelectorAll('path').forEach(pth => { const p = parts[+pth.dataset.i]; bindTip(pth, `<b>${esc(p.label)}</b> ${pct(p.value / total)} · ${esc(fmt(p.value))}`); });
    const lg = el('div', {class: 'legend'}); parts.forEach((p, i) => lg.appendChild(el('span', {}, `<i style="background:${p.color || S[i % 8]}"></i>${esc(p.label)} ${pct(p.value / total)}`))); root.appendChild(lg);
  };
  // sortable, filterable table. cols = [{key, label, fmt, cls, left}], rows = objects
  // opts: sortKey, desc, onDraw, pin (a row predicate: matching rows stay first whatever the sort),
  // keep (a redraw into the same root keeps the reader's sort, filter and search)
  const table = (root, cols, rows, opts = {}) => {
    const was = opts.keep && root._faTable;
    let sortKey = was ? was.sortKey : opts.sortKey || cols[0].key, desc = was ? was.desc : opts.desc !== false, filter = was ? was.filter : () => true, query = was ? was.query : '';
    root._faTable = {get sortKey() { return sortKey; }, get desc() { return desc; }, get filter() { return filter; }, get query() { return query; }};
    const t = el('table'); const thead = el('thead'); const tr = el('tr');
    cols.forEach(c => { const th = el('th', {tabindex: '0', class: c.left ? 'l' : ''}, esc(c.label)); th.addEventListener('click', () => { if (sortKey === c.key) desc = !desc; else { sortKey = c.key; desc = true; } draw(); }); th.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); th.click(); } }); th.dataset.key = c.key; tr.appendChild(th); });
    thead.appendChild(tr); t.appendChild(thead); const tb = el('tbody'); t.appendChild(tb); root.innerHTML = ''; root.appendChild(t);
    const draw = () => {
      const q = query.toLowerCase();
      const vis = rows.filter(filter).filter(r => !q || cols.some(c => String(r[c.key] ?? '').toLowerCase().includes(q)));
      vis.sort((a, b) => { if (opts.pin) { const pa = !!opts.pin(a), pb = !!opts.pin(b); if (pa !== pb) return pa ? -1 : 1; } const x = a[sortKey], y = b[sortKey]; const nx = x == null, ny = y == null; if (nx && ny) return 0; if (nx) return 1; if (ny) return -1; const d = typeof x === 'number' ? x - y : String(x).localeCompare(String(y)); return desc ? -d : d; });
      thead.querySelectorAll('th').forEach(th => th.setAttribute('aria-sort', th.dataset.key === sortKey ? (desc ? 'descending' : 'ascending') : 'none'));
      tb.innerHTML = vis.map(r => '<tr>' + cols.map(c => `<td class="${c.left ? 'l ' : ''}${c.cls ? c.cls(r[c.key], r) : ''}">${c.fmt ? c.fmt(r[c.key], r) : esc(r[c.key])}</td>`).join('') + '</tr>').join('');
      if (opts.onDraw) opts.onDraw(vis);
    };
    draw();
    return { setFilter(fn) { filter = fn; draw(); }, setQuery(q) { query = q; draw(); }, redraw: draw };
  };
  // line / area chart with bands and a crosshair tooltip.
  // opts = {series:[{name, points:[[x,y]...], color, area}], bands:[{name, lo:[[x,y]], hi:[[x,y]], color}],
  //         xFmt, yFmt, height, yMin, yMax, xIsDate, zeroLine, xTicks (explicit x positions), endLabels (false: legend only), right (margin for them, 96)}
  const lines = (root, opts) => {
    const series = opts.series || [], bands = opts.bands || [];
    const W = opts.width || 960, H = opts.height || 280, m = {t: 12, r: opts.right ?? 96, b: 30, l: 60};
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const xs = [], ys = [];
    for (const s of series) for (const [x, y] of s.points) { if (isNum(y)) { xs.push(+x); ys.push(y); } }
    for (const b of bands) for (const arr of [b.lo, b.hi]) for (const [x, y] of arr) { if (isNum(y)) { xs.push(+x); ys.push(y); } }
    if (!xs.length) { root.innerHTML = '<span class="muted">no data</span>'; return; }
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    let y0 = opts.yMin ?? Math.min(...ys), y1 = opts.yMax ?? Math.max(...ys);
    if (opts.zeroLine) { y0 = Math.min(y0, 0); y1 = Math.max(y1, 0); }
    if (y1 === y0) { y1 = y0 + 1; }
    // logY: equal heights are equal percentage moves; it needs every value above zero, else the axis stays linear
    const log = !!opts.logY && !opts.zeroLine && y0 > 0;
    let ticks;
    if (log) { const pad = Math.log(y1 / y0) * 0.05 || 0.01; if (opts.yMin == null) y0 /= Math.exp(pad); if (opts.yMax == null) y1 *= Math.exp(pad);
      ticks = logTicks(y0, y1) || niceTicks(y0, y1).filter(t => t >= y0 && t <= y1); }
    else {
      // data that never goes negative gets an axis that does not either
      const floor0 = opts.yMin == null && y0 >= 0;
      const pad = (y1 - y0) * 0.05; if (opts.yMin == null) y0 = floor0 ? Math.max(0, y0 - pad) : y0 - pad; if (opts.yMax == null) y1 += pad;
      ticks = niceTicks(y0, y1).filter(t => !floor0 || t >= 0).filter(t => (opts.yMin == null || t >= opts.yMin) && (opts.yMax == null || t <= opts.yMax));
      if (opts.yMin == null) y0 = Math.min(y0, ticks[0]); if (opts.yMax == null) y1 = Math.max(y1, ticks[ticks.length - 1]); }
    const fy = log ? (y => Math.log(y)) : (y => y), fy0 = fy(y0), fy1 = fy(y1);
    const X = x => m.l + iw * (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)), Y = y => m.t + ih * (1 - (fy(y) - fy0) / (fy1 - fy0));
    // date axes: two years or more label each year on its January 1 (2021, 2022); shorter spans name the month
    // and the full year (Sep 2026), never a two-digit year that reads as a day. Dates are UTC midnight.
    const years = opts.xIsDate && !opts.xFmt && !opts.xTicks && (x1 - x0) >= 2 * 365.25 * 864e5;
    const xFmt = opts.xFmt || (opts.xIsDate ? (years ? (x => String(new Date(x).getUTCFullYear())) : (x => new Date(x).toLocaleDateString('en-US', {month: 'short', year: 'numeric', timeZone: 'UTC'}))) : (x => String(x)));
    let yearTicks = null;
    if (years) { const first = new Date(x0).getUTCFullYear() + 1, last = new Date(x1).getUTCFullYear(), step = Math.max(1, Math.ceil((last - first + 1) / 8));
      yearTicks = []; for (let yr = first; yr <= last; yr += step) yearTicks.push(Date.UTC(yr, 0, 1)); }
    // the tooltip names the date of the nearest point in full (Oct 30, 2026), whatever the axis labels show; dates
    // arrive as YYYY-MM-DD, which parse as UTC midnight, so they are formatted in UTC to keep the day
    const tipFmt = opts.tipFmt || (opts.xIsDate ? (x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'})) : xFmt);
    const yFmt = opts.yFmt || (y => num(y, 0));
    const xt = []; let lastX = null; for (const t of (opts.xTicks || yearTicks || [0, 1, 2, 3, 4, 5].map(k => x0 + (x1 - x0) * k / 5))) { const lab = xFmt(t); if (lab !== lastX) xt.push(t); lastX = lab; }
    let g = `<svg viewBox="0 0 ${W} ${H}" role="img" data-scale="${log ? 'log' : 'linear'}" aria-label="${esc((opts.aria || 'chart') + (log ? ', log scale' : ''))}">`;
    g += ticks.map(t => `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" stroke="var(--grid)"/>`).join('');
    g += ticks.map(t => `<text x="${m.l - 8}" y="${(Y(t) + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="var(--muted)">${esc(yFmt(t))}</text>`).join('');
    g += xt.map(t => `<text x="${X(t).toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="var(--muted)">${esc(xFmt(t))}</text>`).join('');
    if (opts.zeroLine) g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="var(--muted)" stroke-dasharray="2 3"/>`;
    bands.forEach((b, i) => { const lo = b.lo.filter(p => isNum(p[1])), hi = b.hi.filter(p => isNum(p[1]));
      const path = hi.map((p, j) => (j ? 'L' : 'M') + X(+p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('') + lo.slice().reverse().map(p => 'L' + X(+p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('') + 'Z';
      g += `<path d="${path}" fill="${b.color || S[i % 8]}" opacity="${b.opacity ?? 0.18}"/>`; });
    const ends = [];
    series.forEach((s, i) => { const pts = s.points.filter(p => isNum(p[1])); const color = s.color || S[i % 8];
      const d = pts.map((p, j) => (j ? 'L' : 'M') + X(+p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
      if (s.area && pts.length) g += `<path d="${d}L${X(+pts[pts.length - 1][0]).toFixed(1)} ${Y(opts.zeroLine ? 0 : y0).toFixed(1)}L${X(+pts[0][0]).toFixed(1)} ${Y(opts.zeroLine ? 0 : y0).toFixed(1)}Z" fill="${color}" opacity="0.12"/>`;
      g += `<path d="${d}" fill="none" stroke="${color}" stroke-width="${s.width ?? 2}"${s.dash ? ` stroke-dasharray="${s.dash}"` : ''}${s.opacity != null ? ` opacity="${s.opacity}"` : ''}${s.dash ? ' stroke-linecap="round"' : ''} stroke-linejoin="round"/>`;
      if (pts.length && (s.endLabel ?? opts.endLabels !== false)) ends.push({y: Y(pts[pts.length - 1][1]) + 4, name: s.name}); });
    // end labels sit beside their line's last point, pushed apart so close finishes stay readable
    ends.sort((a, b) => a.y - b.y);
    for (let k = 1; k < ends.length; k++) ends[k].y = Math.max(ends[k].y, ends[k - 1].y + 13);
    const over = ends.length ? ends[ends.length - 1].y - (H - 4) : 0;
    if (over > 0) { ends[ends.length - 1].y -= over; for (let k = ends.length - 2; k >= 0; k--) ends[k].y = Math.min(ends[k].y, ends[k + 1].y - 13); }
    g += ends.map(e => `<text x="${W - m.r + 8}" y="${e.y.toFixed(1)}" font-size="11.5" font-weight="600" fill="var(--ink)">${esc(e.name)}</text>`).join('');
    g += `<line id="cx" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" stroke="var(--muted)" stroke-dasharray="3 3" opacity="0"/>`;
    g += `<rect id="hit" x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent"/></svg>`;
    root.innerHTML = g;
    if (series.length > 1) { const lg = el('div', {class: 'legend'});
      const styled = series.some(s => s.width != null || s.dash);
      series.forEach((s, i) => { const c = s.color || S[i % 8];
        const sw = styled ? `<svg width="22" height="10" style="display:inline-block;vertical-align:middle;overflow:visible"><line x1="1" x2="21" y1="5" y2="5" stroke="${c}" stroke-width="${s.width ?? 2}"${s.dash ? ` stroke-dasharray="${s.dash}"` : ''}${s.opacity != null ? ` opacity="${s.opacity}"` : ''} stroke-linecap="round"/></svg>` : `<i style="background:${c}"></i>`;
        lg.appendChild(el('span', {}, `${sw}${esc(s.name)}`)); });
      bands.forEach((b, i) => { if (b.legend) lg.appendChild(el('span', {}, `<i style="background:${b.color || S[i % 8]};opacity:${Math.min(1, (b.opacity ?? 0.18) * 2.5)}"></i>${esc(b.legend)}`)); });
      root.appendChild(lg); }
    const svg = root.querySelector('svg'), hit = svg.querySelector('#hit'), cx = svg.querySelector('#cx');
    hit.addEventListener('mousemove', ev => { const r = svg.getBoundingClientRect(); const px = (ev.clientX - r.left) * W / r.width; const xv = x0 + (px - m.l) / iw * (x1 - x0);
      cx.setAttribute('x1', px); cx.setAttribute('x2', px); cx.setAttribute('opacity', 1);
      const rows = series.map((s, i) => { let best = null; for (const p of s.points) { if (isNum(p[1]) && (best === null || Math.abs(+p[0] - xv) < Math.abs(+best[0] - xv))) best = p; } return best ? `<div class="r"><span><i style="background:${s.color || S[i % 8]};width:8px;height:8px;display:inline-block;border-radius:2px;margin-right:5px"></i>${esc(s.name)}</span><b>${esc(yFmt(best[1]))}</b></div>` : ''; }).join('');
      let xn = null; for (const s of series) for (const p of s.points) { if (isNum(p[1]) && (xn === null || Math.abs(+p[0] - xv) < Math.abs(xn - xv))) xn = +p[0]; }
      tip.show(ev, `<div style="color:var(--ink2);margin-bottom:3px">${esc(tipFmt(xn ?? xv))}</div>${rows}`); });
    hit.addEventListener('mouseleave', () => { cx.setAttribute('opacity', 0); tip.hide(); });
  };
  // heatmap: opts = {rows:[labels], cols:[labels], values:[[..]], fmt, diverging (blue/red around 0), min, max, color (v -> css, overrides the scale)}
  const heatmap = (root, opts) => {
    const {rows, cols, values} = opts; const fmt = opts.fmt || (v => num(v, 2));
    const flat = values.flat().filter(isNum); let lo = opts.min ?? Math.min(...flat), hi = opts.max ?? Math.max(...flat);
    if (opts.diverging) { const a = Math.max(Math.abs(lo), Math.abs(hi)); lo = -a; hi = a; }
    const color = opts.color ? (v => isNum(v) ? opts.color(v) : 'var(--grid)') : v => { if (!isNum(v)) return 'var(--grid)'; const t = hi === lo ? 0.5 : (v - lo) / (hi - lo);
      if (opts.diverging) { return t < 0.5 ? `color-mix(in oklab, var(--s1) ${Math.round((0.5 - t) * 2 * 100)}%, var(--grid))` : `color-mix(in oklab, var(--s8) ${Math.round((t - 0.5) * 2 * 100)}%, var(--grid))`; }
      return `color-mix(in oklab, var(--s1) ${Math.round(15 + t * 85)}%, var(--surface))`; };
    let h = '<div class="twrap"><table class="heat"><thead><tr><th class="l"></th>' + cols.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>';
    rows.forEach((r, i) => { h += `<tr><td class="l">${esc(r)}</td>` + cols.map((c, j) => { const v = values[i][j]; return `<td style="background:${color(v)};text-align:center" data-r="${i}" data-c="${j}">${isNum(v) ? esc(fmt(v)) : '—'}</td>`; }).join('') + '</tr>'; });
    root.innerHTML = h + '</tbody></table></div>';
    root.querySelectorAll('td[data-r]').forEach(td => bindTip(td, `<b>${esc(rows[+td.dataset.r])}</b> × <b>${esc(cols[+td.dataset.c])}</b>: ${esc(isNum(values[+td.dataset.r][+td.dataset.c]) ? fmt(values[+td.dataset.r][+td.dataset.c]) : '—')}`));
  };
  // glossary: FA.term('beta') or FA.term('beta', 'Beta (vs SPY)') -> marked word with hover explanation
  const G = window.GLOSSARY || {};
  const term = (key, label) => { const k = String(key).toLowerCase(); const e = G[k]; const txt = esc(label ?? key);
    if (!e) return txt; return `<span class="term" data-term="${esc(k)}" tabindex="0">${txt}</span>`; };
  const armTerms = root => { (root || document).querySelectorAll('.term[data-term]').forEach(n => { if (n.dataset.armed) return; n.dataset.armed = '1'; const e = G[n.dataset.term]; if (!e) return;
    const show = ev => { tip.show(ev.clientX != null ? ev : {clientX: n.getBoundingClientRect().left, clientY: n.getBoundingClientRect().bottom}, `<div class="wide">${esc(e[0])}</div>`); if (tipEl) tipEl.classList.add('wide'); };
    const hide = () => { tip.hide(); if (tipEl) tipEl.classList.remove('wide'); };
    n.addEventListener('mousemove', show); n.addEventListener('mouseleave', hide); n.addEventListener('focus', show); n.addEventListener('blur', hide); }); };
  // explain: a collapsible "What am I looking at?" box at the top of a page; html may use FA.term()
  // Its first paragraph becomes the one-line lead and every later paragraph a walkthrough step, so the
  // page opens on a sentence rather than a wall. ``steps`` (optional) are extra targeted steps
  // ({target, title, html}) that run after the paragraphs, outlining the sections they explain.
  const explain = (root, html, open = true, steps = []) => {
    const box = document.createElement('div'); box.innerHTML = html;
    const paras = [...box.children].filter(n => n.tagName === 'P' && n.textContent.trim());
    if (!paras.length) { root.innerHTML = `<details class="explain"${open ? ' open' : ''}><summary>What am I looking at?</summary>${html}</details>`; armTerms(root); return; }
    // A long opening paragraph keeps only its first sentence as the lead; the rest become steps, two sentences each.
    const sentences = paras[0].innerHTML.split(/(?<=[.!?])\s+(?=[A-Z<])/);
    const long = paras[0].textContent.length > 240 && sentences.length > 1;
    const lead = long ? sentences[0] : paras[0].innerHTML, extra = [];
    if (long) for (let k = 1; k < sentences.length; k += 2) extra.push(sentences.slice(k, k + 2).join(' '));
    const rest = [...extra, ...paras.slice(1).map(n => n.innerHTML)].map(h => ({target: null, title: 'How to read this page', html: `<p>${h}</p>`}));
    intro(root, {lead, steps: [...rest, ...steps]}); };
  // modal: FA.modal(html) opens an overlay; returns the modal element. Esc / backdrop / × close it.
  // Closing one fires 'fa:overlay-closed' on document; FA.overlayOpen() says whether one is still open.
  const modal = html => { const ov = el('div', {class: 'overlay', role: 'dialog', 'aria-modal': 'true'}); const box = el('div', {class: 'modal'}, `<button class="x" aria-label="Close">×</button>${html}`);
    ov.appendChild(box); document.body.appendChild(ov); const close = () => { if (!ov.isConnected) return; ov.remove(); document.removeEventListener('keydown', onKey); document.dispatchEvent(new Event('fa:overlay-closed')); };
    const onKey = e => { if (e.key === 'Escape') close(); }; document.addEventListener('keydown', onKey);
    ov.addEventListener('click', e => { if (e.target === ov) close(); }); box.querySelector('.x').addEventListener('click', close); box.querySelector('.x').focus(); armTerms(box); return box; };
  // card help: FA.help(card, {lead, sections}) -> one ⓘ button in the card's h2 opening a modal with the
  // lead, the sections (html or render(el)) and "Terms on this card"; FA.armHelp gives every card with
  // glossary terms a terms-only button. Both are idempotent; armHelp re-adds a button an h2 rewrite removed.
  const termsIn = card => { const seen = new Set(), out = [];
    card.querySelectorAll('.term[data-term]').forEach(n => { const k = n.dataset.term; if (seen.has(k) || !G[k]) return; seen.add(k);
      // the card's own wording when it names the term ("WACC", "fair value / share"); else the term itself ("Long-term date" -> "Long-term gain")
      const lab = n.textContent.trim(), name = lab.toLowerCase().includes(k) ? lab : k; out.push({key: k, label: name.charAt(0).toUpperCase() + name.slice(1), def: G[k][0], url: G[k][1]}); }); return out; };
  const openHelp = card => { const spec = card._faHelp || {}, secs = spec.sections || [], terms = termsIn(card);
    const box = modal(`<h3>${esc(helpTitle(card.querySelector(':scope > h2')))}</h3>` + (spec.lead ? `<p class="help-lead">${spec.lead}</p>` : '') +
      secs.map((s, i) => `<div class="help-sec"><h4>${esc(s.title)}</h4><div data-sec="${i}">${s.html || ''}</div></div>`).join('') +
      (terms.length ? `<div class="help-terms"><h4>Terms on this card</h4><ul>${terms.map(t => `<li data-term="${esc(t.key)}"><b>${esc(t.label)}</b> — ${esc(t.def)} <a href="${esc(t.url)}" target="_blank" rel="noopener">More ↗</a></li>`).join('')}</ul></div>` : ''));
    secs.forEach((s, i) => { if (!s.render) return; const slot = box.querySelector(`[data-sec="${i}"]`);
      try { s.render(slot); } catch (err) { slot.innerHTML = '<span class="muted">Diagram unavailable.</span>'; } });
    armTerms(box); return box; };
  const helpButton = card => { const h = card.querySelector(':scope > h2'); if (!h || h.querySelector('.card-help')) return;
    const b = el('button', {class: 'card-help', type: 'button', 'aria-label': `Explain: ${helpTitle(h)}`, title: 'Explain this card'}, 'ⓘ');
    b.addEventListener('click', () => openHelp(card)); h.appendChild(b); };
  const help = (card, spec) => { if (!card) return; card._faHelp = spec || {}; helpButton(card); };
  const armHelp = root => { helpTargets(root || document).forEach(c => { if (c.dataset.help === 'none') return;
    if (c._faHelp || c.querySelector('.term[data-term]')) helpButton(c); }); };
  // flow: an arithmetic chain of labelled boxes joined by operators; the last box is the answer
  const flow = (steps, o = {}) => `<div class="flow" role="img" aria-label="${esc(o.label || steps.map(s => `${s.op ? s.op + ' ' : ''}${s.label} ${s.value}`).join(' '))}">` +
    steps.map((s, i) => `${s.op ? `<span class="op">${esc(s.op)}</span>` : ''}<span class="box${i === steps.length - 1 ? ' last' : ''}"><span class="k">${esc(s.label)}</span><span class="v">${esc(s.value)}</span></span>`).join('') + '</div>';
  // readGrid: a 3x3 mini heatmap explaining a sensitivity grid (value rises with the column, falls with the row)
  const readGrid = (o = {}) => { const names = ['lower', 'base', 'higher'];
    let h = `<div class="readgrid"><p class="readgrid-cap">Rows: ${o.rowLabel || 'first assumption'}, lower to higher. Columns: ${o.colLabel || 'second assumption'}, lower to higher.</p><table class="heat mini"><thead><tr><th class="l"></th>${names.map(n => `<th>${n}</th>`).join('')}</tr></thead><tbody>`;
    [0, 1, 2].forEach(i => { h += `<tr><td class="l">${names[i]}</td>` + [0, 1, 2].map(j => { const t = j - i;
      const bg = t > 0 ? `color-mix(in oklab, var(--s1) ${30 + 25 * t}%, var(--surface))` : t < 0 ? `color-mix(in oklab, var(--s8) ${30 - 25 * t}%, var(--surface))` : 'var(--surface)';
      return `<td class="${i === 1 && j === 1 ? 'base' : ''}" style="background:${bg};text-align:center">${t > 0 ? '▲' : t < 0 ? '▼' : i === 1 ? '=' : '≈'}</td>`; }).join('') + '</tr>'; });
    return h + `</tbody></table><ul class="readgrid-notes"><li>${o.highText || 'Blue cells are values above the price.'}</li><li>${o.lowText || 'Red cells are values below the price.'}</li><li>${o.baseText || 'The outlined cell is the base case.'}</li></ul></div>`; };
  // tour: FA.tour(steps) walks the reader through the page one step at a time.
  // steps = [{target: '#css-selector' or null, title, html}]; a missing or hidden target is skipped, a null one shows no
  // highlight. Targeted steps run in page order, whatever order a page's cards were arranged in; untargeted ones keep
  // their slots.
  const tour = steps => {
    const at = st => { const n = st.target && document.querySelector(st.target); return n && n.getClientRects().length ? n : null; };
    const live = steps.filter(st => !st.target || at(st)); if (!live.length) return;
    const slots = live.map((st, k) => st.target ? k : -1).filter(k => k >= 0);
    const byPage = slots.map(k => live[k]).sort((a, b) => { const x = at(a), y = at(b);
      return x === y ? 0 : x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1; });
    slots.forEach((k, j) => { live[k] = byPage[j]; });
    document.querySelectorAll('.tour-card').forEach(n => n.remove());
    let i = 0, lit = null; const card = el('div', {class: 'tour-card', role: 'dialog', 'aria-live': 'polite', 'aria-label': 'Page walkthrough'});
    document.body.appendChild(card);
    const close = () => { if (lit) lit.classList.remove('tour-on'); card.remove(); document.removeEventListener('keydown', onKey); };
    const onKey = e => { if (e.key === 'Escape') close(); else if (e.key === 'ArrowRight' && i < live.length - 1) go(i + 1); else if (e.key === 'ArrowLeft' && i > 0) go(i - 1); };
    const go = n => { i = n; const st = live[i]; if (lit) lit.classList.remove('tour-on'); lit = st.target ? document.querySelector(st.target) : null;
      if (lit) { lit.classList.add('tour-on'); if (lit.tagName === 'DETAILS') lit.open = true; lit.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center'}); }
      card.innerHTML = `<button class="x" aria-label="Close walkthrough">×</button><div class="step">Step ${i + 1} of ${live.length}</div><h3>${esc(st.title)}</h3>${st.html}` +
        `<div class="nav"><button class="btn quiet" data-a="back"${i ? '' : ' disabled'}>Back</button><button class="btn" data-a="next">${i === live.length - 1 ? 'Done' : 'Next'}</button></div>`;
      card.querySelector('.x').onclick = close; card.querySelector('[data-a=back]').onclick = () => i && go(i - 1);
      card.querySelector('[data-a=next]').onclick = () => (i === live.length - 1 ? close() : go(i + 1)); card.querySelector('[data-a=next]').focus(); armTerms(card); };
    document.addEventListener('keydown', onKey); go(0); return card; };
  // intro: FA.intro(root, {lead, steps}) -- one plain sentence and a "How to read this page" button that starts the tour.
  // A layer over the page (the live one) adds its own steps through window.FA_TOUR_EXTRA(), read when the tour starts.
  const intro = (root, o) => { const has = o.steps && o.steps.length;
    root.innerHTML = `<div class="intro"><p>${o.lead}</p>${has ? `<button class="btn" type="button">${esc(o.label || 'How to read this page')}</button>` : ''}</div>`;
    if (has) root.querySelector('.btn').addEventListener('click', () => tour([...(window.FA_TOUR_EXTRA ? window.FA_TOUR_EXTRA() : []), ...o.steps]));
    armTerms(root); };
  const armAll = () => { armTerms(document); armHelp(document); };
  document.addEventListener('DOMContentLoaded', armAll); setTimeout(armAll, 0);
  // help targets: .card or section with a direct-child h2, outside modals and tour cards
  const helpTargets = root => { root = root || document; const sel = '.card, section';
    const list = [...(root.matches && root.matches(sel) ? [root] : []), ...root.querySelectorAll(sel)];
    return list.filter(n => n.querySelector(':scope > h2') && !n.closest('.modal, .tour-card')); };
  const helpTitle = h => [...h.childNodes].filter(n => !(n.classList && n.classList.contains('card-help'))).map(n => n.textContent).join('').trim();
  // #fa-audit: tests open the page with this hash; the result is written as JSON into the DOM for --dump-dom
  const audit = () => {
    const cards = helpTargets(document).map(c => { const h = c.querySelector(':scope > h2'); const btns = h.querySelectorAll('.card-help');
      const kind = c.dataset.help === 'none' ? 'exempt' : !btns.length ? 'none' : (c._faHelp ? 'authored' : 'fallback');
      let m = null;
      if (btns.length) { btns[0].click(); const box = document.querySelector('.overlay .modal');
        if (box) { m = {title: (box.querySelector('h3') || {}).textContent || '', lead: (box.querySelector('.help-lead') || {}).textContent || '',
          sections: [...box.querySelectorAll('.help-sec > h4')].map(n => n.textContent), terms: [...box.querySelectorAll('.help-terms li')].map(n => n.dataset.term),
          links: [...box.querySelectorAll('.help-terms a')].map(a => a.getAttribute('href')), text: box.textContent,
          authored: [...box.querySelectorAll('.help-lead, .help-sec')].map(n => n.textContent).join(' ')};
          box.querySelector('.x').click(); } }
      return {h2: helpTitle(h), hidden: !!c.closest('[hidden]'), help: kind, buttons: btns.length, modal: m}; });
    const s = document.createElement('script'); s.type = 'application/json'; s.id = 'fa-audit';
    s.textContent = JSON.stringify({help_links: document.querySelectorAll('a.help').length, cards}).replace(/</g, '\\u003c');
    document.body.appendChild(s); };
  if (location.hash === '#fa-audit') setTimeout(audit, 60);
  // Headline analysis links scroll within the page. The artifact viewer restricts hash use, so they never touch location.
  const summaryJump = e => { const a = e.target.closest && e.target.closest('[data-summary-target]'); if (!a) return;
    if (e.type === 'keydown') { if (e.key !== 'Enter' && e.key !== ' ') return; e.preventDefault(); }
    const el = document.getElementById(a.dataset.summaryTarget); if (el && !el.hidden) el.scrollIntoView({behavior: 'smooth'}); };
  document.addEventListener('click', summaryJump); document.addEventListener('keydown', summaryJump);
  const overlayOpen = () => !!document.querySelector('.overlay');
  // a live page's latest price for a symbol, else the build-time figure: a static page, no quote yet, or no usable price
  const livePrice = (sym, fallback) => { const q = ((window.DATA || {}).live_quotes || {})[sym];
    return q && isNum(q.price) && q.price > 0 ? q.price : fallback; };
  // a card's kind from its markup: data-edge="analysis" or "news"
  const edges = root => (root || document).querySelectorAll('[data-edge]').forEach(n => {
    n.classList.toggle('edge-analysis', n.dataset.edge === 'analysis'); n.classList.toggle('edge-news', n.dataset.edge === 'news'); });
  return { S, livePrice, edges, money, moneyS, moneyC, niceTicks, tour, intro, pct, num, cls, esc, el, bars, donut, table, lines, heatmap, bindTip, tip, isNum, term, armTerms, explain, modal, overlayOpen, help, armHelp, flow, readGrid, glossary: G };
})();
// A page script registers its parts: PAGE.add({bind(), draw()}). bind() runs once (listeners on fixed
// elements, controls); draw() rebuilds the part's cards from window.DATA and is safe to call again, which
// the live layer does on every tick. render() ends the page script with PAGE.bind(); PAGE.draw();
window.PAGE = window.PAGE || (() => { const parts = []; let bound = false;
  return {parts, add(part) { parts.push(part); return part; },
    bind() { if (bound) return; bound = true; FA.edges(document); parts.forEach(p => { if (p.bind) p.bind(); }); },
    // a redraw replaces glossary terms and h2 text: arm them again as the first load does
    draw() { if (!parts.length) return; parts.forEach(p => { if (p.draw) p.draw(); }); FA.armTerms(document); FA.armHelp(document); FA.edges(document); }}; })();
"""


def render(title: str, data: dict, body: str, script: str, description: str | None = None) -> str:
    """One artifact-ready HTML fragment: <title>, tokens and CSS, the body markup, the data, the toolkit, the build script."""
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    glossary = json.dumps({k: list(v) for k, v in GLOSSARY.items()}, separators=(",", ":")).replace("</", "<\\/")
    # ``title`` and ``description`` are the only caller-supplied strings that land
    # in markup rather than in JSON, and callers pass live values into them -- a
    # symbol, a fund name. Escaping here rather than at each call site is the only
    # placement a new renderer cannot forget: an unescaped symbol of
    # ``X</title><h1>...</h1><script>...</script><title>y`` closed the title and put
    # both an arbitrary heading and an executable script at the top of the page.
    # ``quote=False`` is correct only because both land in TEXT below -- it keeps an
    # apostrophe in ``Moody's Baa`` readable. Anything that moves either into an
    # attribute (``<meta content=...>``, ``title=``, ``aria-label=``) needs
    # ``quote=True`` in the same edit, or this escape stops closing the hole.
    title = html_mod.escape(title, quote=False)
    desc = (
        f'<p class="sub" id="fa-desc">{html_mod.escape(description, quote=False)}</p>'
        if description
        else ""
    )
    return (
        f"<title>{title}</title>\n<style>{CSS}</style>\n"
        f"{desc}{body}\n"
        f"<script>window.DATA = {payload}; window.GLOSSARY = {glossary};</script>\n"
        f"<script>{JS}</script>\n"
        f"<script>{script}\nPAGE.bind(); PAGE.draw();</script>\n"
    )


def standalone(fragment: str) -> str:
    """A whole HTML document from a ``render`` fragment, for opening in a browser from a file.

    The Artifact host adds this wrapper when it publishes a page. A session with no Artifact tool
    (a model from another provider, a headless host) saves the page locally instead, and a bare
    fragment opened from disk has no doctype (quirks mode) and no charset (the dashes and arrows
    in the text turn to mojibake). A fragment that already is a document is returned unchanged.
    """
    if fragment.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        return fragment
    title, rest = "", fragment
    if fragment.startswith("<title>") and "</title>" in fragment:
        end = fragment.index("</title>") + len("</title>")
        title, rest = fragment[:end], fragment[end:].lstrip("\n")
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"{title}\n</head>\n<body>\n{rest}</body>\n</html>\n"
    )


# The live layer: only ``live_document`` (the local live app) adds it; ``render`` never does.
LIVE_CSS = """
.live-status{position:sticky;top:0;z-index:8;display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;margin:-4px 0 10px;padding:6px 10px;
 background:var(--surface);border:1px solid var(--ring);border-radius:6px;font-size:12.5px;color:var(--ink2)}
.live-status[hidden]{display:none}.live-status [data-k=msg]{font-weight:600;color:var(--ink)}.live-status [data-k=hold]{color:var(--muted)}
.live-status [data-k=banner]{flex-basis:100%;color:var(--warn);font-weight:600}
.live-status.alert{border-color:color-mix(in oklab,var(--warn) 55%,var(--ring));border-left:4px solid var(--warn);background:color-mix(in oklab,var(--warn) 12%,var(--surface))}
.live-status.alert [data-k=msg]{color:var(--warn)}
.live-stamp{margin:0 0 6px;font-size:12px;color:var(--muted)}
@keyframes fa-tick-up{from{background:color-mix(in oklab,var(--up) 32%,transparent)}to{background:transparent}}
@keyframes fa-tick-down{from{background:color-mix(in oklab,var(--down) 32%,transparent)}to{background:transparent}}
.tick-up{animation:fa-tick-up .8s ease-out;border-radius:3px}.tick-down{animation:fa-tick-down .8s ease-out;border-radius:3px}
.live-status [data-k=upd]{color:var(--muted);font-variant-numeric:tabular-nums}
.static-chip{margin-left:8px;padding:1px 7px;border:1px solid var(--ring);border-radius:999px;font-size:11px;font-weight:500;color:var(--muted);vertical-align:2px;white-space:nowrap}
.static-chip[hidden]{display:none}
@keyframes fa-live-pulse{50%{opacity:.3}}
.live-chip{margin-left:8px;display:inline-flex;align-items:center;gap:5px;padding:1px 8px;border:1px solid color-mix(in oklab,var(--up) 45%,var(--ring));border-radius:999px;
 background:color-mix(in oklab,var(--up) 12%,transparent);font-size:11px;font-weight:600;color:var(--up);vertical-align:2px;white-space:nowrap}
.live-chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;animation:fa-live-pulse 2s ease-in-out infinite}
.live-chip[hidden]{display:none}
.is-live{box-shadow:inset 3px 0 0 color-mix(in oklab,var(--up) 70%,transparent)}
.arranged>.card{margin:0 0 24px}.arranged>.grid2{margin-bottom:24px}
.is-fixed{box-shadow:inset 3px 0 0 color-mix(in oklab,var(--muted) 45%,transparent)}
.is-news{box-shadow:inset 3px 0 0 var(--warn)}
.tour-legend p{display:flex;align-items:center;flex-wrap:wrap;gap:6px}.tour-legend .live-chip,.tour-legend .static-chip{margin-left:0}
.tl-edge{display:inline-block;width:4px;height:18px;border-radius:2px;margin-right:2px}.tl-edge.live{background:var(--up)}
.tl-edge.fixed{background:color-mix(in oklab,var(--muted) 45%,transparent)}.tl-edge.news{background:var(--warn)}
.stale{opacity:.45}
@media (prefers-reduced-motion: reduce){.tick-up,.tick-down,.live-chip::before{animation:none}}
"""

LIVE_JS = r"""
(() => {
  const C = window.LIVE_CONFIG || {}, bar = document.getElementById('live-status');
  if (!bar) return;
  document.body.prepend(bar);
  const part = k => bar.querySelector(`[data-k=${k}]`), msg = part('msg'), hold = part('hold'), banner = part('banner'), upd = part('upd');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  // the viewer's own time zone
  const tm = iso => new Date(iso).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit'});
  const tms = iso => new Date(iso).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit', second: '2-digit'});
  const dm = iso => new Date(iso).toLocaleDateString('en-US', {month: 'short', day: 'numeric'});
  // anything but a live session with fresh quotes reads as a warning: closed, no quotes, frozen, server stopped
  const say = (text, alert = true, updated = '') => { msg.textContent = text; upd.textContent = updated; upd.hidden = !updated;
    bar.hidden = false; bar.classList.toggle('alert', alert); };
  // "read" is the accounts read the brief took, the same word the fixed cards' chips use; the date shows only on a later day
  const day = iso => (dm(iso) === dm(new Date().toISOString()) ? '' : `${dm(iso)} `) + tm(iso);
  if (C.holdings_as_of) { hold.textContent = `Accounts read ${day(C.holdings_as_of)}`;
    hold.title = 'Shares, cash and the analysis stay as of this read; only prices update. Run the brief again to read the accounts anew.'; }
  bar.hidden = !C.holdings_as_of;
  let pending = null, frozen = false, quotes = {}, moved = {}, source = 'delayed', phase = 'session', now = Date.now(), lastSession = null;
  // a cell is known by its symbol, its field and its place among cells with both
  const key = n => n.dataset.live + '|' + (n.dataset.field || '');
  const texts = () => { const m = new Map(); document.querySelectorAll('[data-live]').forEach(n => { const k = key(n); if (!m.has(k)) m.set(k, []); m.get(k).push(n.textContent); }); return m; };
  const DIG = /\d[\d,]*(?:\.\d+)?/;
  const signed = s => { const m = DIG.exec(s || ''); if (!m) return null; const v = parseFloat(m[0].replace(/,/g, ''));
    return /[-−]\s*\$?$/.test(s.slice(0, m.index)) ? -v : v; };
  // the number tweens inside the new text's own wording; texts whose wording differs just switch
  const tween = (n, from, to) => { const a = DIG.exec(from), b = DIG.exec(to);
    if (still || !a || !b || from.replace(DIG, '#') !== to.replace(DIG, '#') || n.childNodes.length !== 1 || n.firstChild.nodeType !== 3) return;
    const x = parseFloat(a[0].replace(/,/g, '')), y = parseFloat(b[0].replace(/,/g, '')), dp = (b[0].split('.')[1] || '').length;
    const fmt = v => v.toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp, useGrouping: b[0].includes(',') || Math.abs(y) < 1000});
    const t0 = performance.now(), node = n.firstChild;
    const step = t => { if (!node.isConnected || node.data === to) return; const k = Math.min(1, (t - t0) / 400);
      node.data = k < 1 ? to.slice(0, b.index) + fmt(x + (y - x) * k) + to.slice(b.index + b[0].length) : to; if (k < 1) requestAnimationFrame(step); };
    node.data = from; requestAnimationFrame(step);
    setTimeout(() => { node.data = to; }, 450); };   // a hidden tab runs no frames: the number still lands
  const flash = (n, up) => { if (still) return; n.classList.remove('tick-up', 'tick-down'); void n.offsetWidth; n.classList.add(up ? 'tick-up' : 'tick-down');
    setTimeout(() => n.classList.remove('tick-up', 'tick-down'), 800); };
  // The status bar names the sources and the update time; a price's own source and time are its hover text, so
  // nothing beside a number appears or moves when quotes land. Stale means a quote stopped updating during the
  // session: its time has not advanced for 3 minutes. A quote's age alone says nothing, since Yahoo serves some
  // symbols 10-15 minutes late by design (VIX, Russell 2000, Treasury yields, futures) and they still move every
  // minute. After the close every quote is old and its closing price is final, so nothing dims.
  const marks = () => { Object.entries(quotes).forEach(([s, q]) => { if (q && q.as_of && (!moved[s] || moved[s].as_of !== q.as_of)) moved[s] = {as_of: q.as_of, at: now}; });
    document.querySelectorAll('[data-live]').forEach(n => { const s = n.dataset.live, q = quotes[s];
      if (q && q.as_of) n.title = `${q.realtime ? 'E*Trade real-time' : 'Yahoo, delayed'} · ${tm(q.as_of)}`;
      n.classList.toggle('stale', phase === 'session' && !!q && !!moved[s] && now - moved[s].at > 180 * 1000); }); };
  const flush = () => { const ev = pending; if (!ev) return; pending = null; quotes = ev.quotes || {};
    const D = window.DATA || {}, into = 'totals' in D ? D : D.indices, der = ev.derived || {};
    if (der.quotes && typeof der.quotes === 'object') D.live_quotes = der.quotes;   // a generic page: raw quotes, its own draw() does the sums
    else if (into && typeof into === 'object') Object.keys(der).forEach(k => { into[k] = der[k]; });
    const before = texts();
    try { PAGE.draw(); } catch (err) { console.error('live draw failed', err); }
    const seen = new Map();
    document.querySelectorAll('[data-live]').forEach(n => { const k = key(n), i = seen.get(k) || 0; seen.set(k, i + 1);
      const old = (before.get(k) || [])[i], cur = n.textContent; if (old === undefined || old === cur) return;
      const a = signed(old), b = signed(cur); if (a !== null && b !== null && a !== b) flash(n, b > a);
      tween(n, old, cur); });
    marks(); stamp(); };
  const status = ev => {
    if (ev.frozen) { say(''); banner.hidden = false; banner.textContent = `Built ${dm(C.built_at)}. Run ${C.rerun || 'the brief (or market analysis)'} to go live again.`; return; }
    if (ev.phase === 'session') { if (!Object.keys(ev.quotes || {}).length) say('Delayed · no fresh quotes');
      else say(ev.source === 'live' ? 'Live' : 'Delayed', false,
        `Prices updated ${tms(ev.t)} (${ev.source === 'live' ? 'E*Trade real-time + Yahoo' : 'Yahoo'}, 1–15 min behind)`); }
    else say(ev.close ? `Market closed · prices as of the ${tm(ev.close)} close`
      : lastSession ? `Market closed · last tick ${tm(lastSession)}` : 'Market closed'); };
  // Cards a page marks data-static hold figures read when the page was built: during a live session each carries a
  // chip in its title, so a reader never takes them for live. Off session nothing is live and the bar says so.
  const stamp = () => { const card = document.getElementById('summary-card');
    if (card && C.built_at && !frozen) { let p = card.querySelector('.live-stamp'); if (!p) { p = document.createElement('p'); p.className = 'live-stamp'; card.prepend(p); }
      p.textContent = `Analysis written ${tm(C.built_at)}; ` + (phase === 'session' ? "its figures don't update while prices do" : 'prices as of the close'); }
    document.querySelectorAll('[data-static]').forEach(sec => { const h = sec.querySelector('h2'); if (!h || !C.built_at) return;
      let c = h.querySelector('.static-chip'); if (!c) { c = document.createElement('span'); c.className = 'static-chip'; h.append(c); }
      c.textContent = sec.dataset.static ? `${sec.dataset.static} as of ${tm(C.built_at)}` : `Not live · read ${tm(C.built_at)}`;
      c.hidden = phase !== 'session' || frozen; });
    // cards marked data-live-card redraw on every poll: during a session with quotes they carry a green Live chip, first
    // in the title, and a green edge, so the eye finds what moves
    const on = phase === 'session' && !frozen && Object.keys(quotes).length > 0;
    document.querySelectorAll('[data-live-card]').forEach(sec => { const h = sec.querySelector('h2'); if (!h) return;
      let c = h.querySelector('.live-chip'); if (!c) { c = document.createElement('span'); c.className = 'live-chip'; h.insertBefore(c, h.querySelector('.static-chip')); }
      c.textContent = 'Live'; c.hidden = !on;
      c.title = `Prices refresh every ${C.every || 15} seconds. ` + (source === 'live' ? 'E*Trade quotes are real-time; Yahoo quotes run 1–15 minutes behind.'
        : 'Yahoo quotes run 1–15 minutes behind.') + ' Hover a price for its own time.'; });
    // during the session every card and top tile carries an edge: green when it moves with prices, grey when fixed
    // (the headline card keeps its own). A top tile is live when it holds a live price.
    // Headlines take amber: what changed since the last brief, from the other skills. A card that names its own kind
    // (data-edge: analysis, news) keeps that edge at all times.
    document.querySelectorAll('.card:not(.summary-card):not([data-edge]), #tiles > .tile').forEach(n => {
      const news = n.id === 'headlines-card', live = !news && (n.matches('[data-live-card]') || (n.matches('.tile') && !!n.querySelector('[data-live]')));
      n.classList.toggle('is-news', on && news); n.classList.toggle('is-live', on && live); n.classList.toggle('is-fixed', on && !live && !news); }); };
  // The walkthrough's steps for this layer: the status bar, and the kinds of card with a legend drawn in their own styles.
  window.FA_TOUR_EXTRA = () => { const read = C.built_at ? tm(C.built_at) : 'build time';
    const leg = (edge, chip, text) => `<p><span class="tl-edge ${edge}"></span>${chip}${text}</p>`;
    return [
      {target: '#live-status', title: 'Live prices', html: `<p>During US market hours the page refreshes prices every ${C.every || 15} seconds. "Prices updated" is the last refresh. E*Trade quotes are real-time; Yahoo quotes run 1–15 minutes behind. Hover a price for its own time.</p>` +
        (C.holdings_as_of ? '<p>"Accounts read" is when the brief read your accounts. Shares, cash and the analysis stay as of then until the brief runs again.</p>' : '') +
        '<p>Outside market hours the bar turns amber and names the close the prices come from.</p>'},
      {target: '.arranged [data-live-card]', title: 'Kinds of card', html: '<div class="tour-legend">' +
        (document.getElementById('headlines-card') ? leg('news', '<b>Headlines</b>', ' What changed since the last brief, from the other skills.') : '') +
        leg('live', '<span class="live-chip">Live</span>', ' Moves with every price refresh.') +
        leg('fixed', `<span class="static-chip">Not live · read ${read}</span>`, ' Read when the page was built; it stays put.') +
        '<p>During market hours the cards run in that order, each group ranked by what matters most today. A card whose data is older than the prices sits lower, oldest last. A card with both chips mixes live prices with figures read earlier. Outside market hours nothing moves, so the edges and chips go away.</p></div>'},
    ]; };
  // Once, on the first event: during the session the cards run headlines, then live cards, then fixed ones; outside it
  // headlines, then the rest together. Inside a group, cards on data older than the prices (data-stale-sessions) sort
  // below current ones, oldest last; then the analysis's data-order ranks first, the rest keep page order.
  // Cards pair two to a row within their group; a data-wide card takes the whole row without breaking a pair that waits
  // for its second card, so a group's odd one out ends the group, full width.
  // Done on load only, so nothing moves while someone reads.
  let arranged = false;
  const arrange = () => { arranged = true;
    const order = ((document.getElementById('summary-card') || {}).dataset || {}).order;
    const rank = new Map((order || '').split(' ').filter(Boolean).map((id, i) => [id, i]));
    const all = [...document.querySelectorAll('.card')].filter(c => !c.classList.contains('summary-card') && !c.parentElement.closest('.card'));
    if (!all.length) return;
    const outer = n => { while (n.parentElement && n.parentElement.classList.contains('grid2')) n = n.parentElement; return n; };
    const anchor = outer(all[0]), flow = document.createElement('div'); flow.className = 'arranged'; anchor.before(flow);
    const group = c => c.id === 'headlines-card' ? 0 : phase !== 'session' || c.matches('[data-live-card]') ? 1 : 2;
    const behind = c => +c.dataset.staleSessions || 0;   // sessions the card's data runs behind the prices; 0 when current
    const key = (c, i) => [c.hidden ? 9 : group(c), behind(c), rank.has(c.id) ? rank.get(c.id) : 1000 + i];
    const sorted = all.map((c, i) => ({c, k: key(c, i)})).sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.k[2] - b.k[2]);
    const wrappers = new Set(all.map(c => c.parentElement).filter(p => p.classList.contains('grid2')));
    let held = null;
    const put = (c, g) => { if (held && held.g !== g) { flow.append(held.c); held = null; }
      if (g === 9 || c.hasAttribute('data-wide')) { flow.append(c); return; }
      if (!held) { held = {c, g}; return; }
      const pair = document.createElement('div'); pair.className = 'grid2 pair'; pair.append(held.c, c); flow.append(pair); held = null; };
    sorted.forEach(({c, k}) => put(c, k[0]));
    if (held) flow.append(held.c);
    wrappers.forEach(w => { if (!w.querySelector('.card')) w.remove(); }); };
  const apply = ev => { if (!ev || typeof ev !== 'object' || frozen) return;
    if (ev.reload) { location.reload(); return; }   // the page was rebuilt on the server
    if (ev.static) { bar.hidden = true; return; }   // a page with nothing live: no bar, no edges, chat only
    if (ev.frozen) { frozen = true; pending = null; status(ev); stamp(); return; }
    phase = ev.phase === 'session' ? 'session' : 'off'; now = Date.parse(ev.t) || Date.now(); source = ev.source === 'live' ? 'live' : 'delayed';
    if (!arranged && C.arrange !== false) arrange();
    if (phase === 'session') lastSession = ev.t;
    status(ev); stamp();
    pending = ev;   // the latest event wins while a chart or modal is open
    if (!FA.overlayOpen()) flush(); };
  document.addEventListener('fa:overlay-closed', () => { if (!FA.overlayOpen()) flush(); });
  let src = null, fails = 0;
  const connect = () => { if (!C.stream_url || frozen) return;
    src = new EventSource(C.stream_url);
    src.onopen = () => { fails = 0; };
    src.onmessage = m => { fails = 0; let ev; try { ev = JSON.parse(m.data); } catch (err) { return; } apply(ev); if (frozen) src.close(); };
    src.onerror = () => { fails += 1;
      if (fails >= 3) { src.close(); say(`Server stopped. Run ${C.rerun || 'the brief'} to restart.`);
        window.LIVE_GONE = true; document.dispatchEvent(new Event('fa:server-gone')); return; }
      say('Disconnected, retrying');
      if (src.readyState === EventSource.CLOSED) setTimeout(connect, 3000); }; };
  window.LIVE = {apply};
  connect();
})();
"""


# The chat panel: only ``live_document`` with a ``chat_url`` adds it. It asks Claude through the live server, which
# answers in server-sent events in the POST response body.
CHAT_CSS = """
body:has(#chat-bar){padding-bottom:84px}
.chat-bar{position:fixed;left:50%;bottom:14px;transform:translateX(-50%);z-index:15;display:flex;align-items:flex-end;gap:6px;
 width:min(300px,calc(100vw - 24px));padding:5px 6px 5px 14px;background:var(--surface);border:1px solid var(--ring);border-radius:20px;
 box-shadow:0 4px 18px rgba(0,0,0,.14);transition:width .18s ease-out}
.chat-bar:hover,.chat-bar:focus-within,.chat-bar.open{width:min(680px,calc(100vw - 24px))}
.chat-bar textarea{flex:1;min-width:0;font:inherit;color:var(--ink);background:transparent;border:0;outline:0;resize:none;
 padding:5px 0;max-height:132px;line-height:1.4}
.chat-bar textarea::placeholder{color:var(--muted)}
.chat-bar textarea:disabled{cursor:not-allowed}
.chat-bar button{font:inherit;font-size:12.5px;border:1px solid var(--s1);color:var(--ink);background:var(--surface);border-radius:999px;padding:4px 12px;cursor:pointer;white-space:nowrap}
.chat-bar button:disabled{opacity:.45;cursor:not-allowed}
.chat-bar.off{border-style:dashed;box-shadow:none}
.chat-panel{position:fixed;left:50%;bottom:64px;transform:translateX(-50%);z-index:15;width:min(680px,calc(100vw - 24px));max-height:min(60vh,560px);
 display:flex;flex-direction:column;background:var(--surface);color:var(--ink);border:1px solid var(--ring);border-top:3px solid var(--s1);
 border-radius:8px;box-shadow:0 12px 40px rgba(0,0,0,.28);animation:fa-chat-up .16s ease-out}
@keyframes fa-chat-up{from{transform:translate(-50%,12px);opacity:0}to{transform:translate(-50%,0);opacity:1}}
.chat-head{display:flex;align-items:center;gap:8px;padding:8px 10px 8px 14px;border-bottom:1px solid var(--grid);font-size:12.5px;color:var(--ink2)}
.chat-head .t{font-weight:600;color:var(--ink)}.chat-head .sp{flex:1}
.chat-ctx{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--grid);border-radius:999px;padding:1px 4px 1px 9px;max-width:50%;overflow:hidden}
.chat-ctx span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chat-head button{font:inherit;font-size:12px;color:var(--ink2);background:transparent;border:1px solid transparent;border-radius:999px;padding:2px 8px;cursor:pointer}
.chat-head button:hover{border-color:var(--grid);color:var(--ink)}
.chat-ctx button{padding:0 5px}
.chat-head button:disabled{opacity:.45;cursor:not-allowed}
.chat-head{cursor:grab;user-select:none;-webkit-user-select:none;touch-action:none}.chat-panel.moving .chat-head{cursor:grabbing}
.chat-head .t,.chat-head button{white-space:nowrap}
.chat-panel.float{box-sizing:border-box;transform:none;bottom:auto;animation:none;max-height:none;resize:both;overflow:hidden;min-width:340px;min-height:240px}
.chat-panel.float .chat-head{flex-wrap:wrap}.chat-panel.float .chat-ctx{order:1;max-width:100%}
.chat-panel.float .chat-bar{position:static;transform:none;width:auto;margin:0 16px 14px 10px;box-shadow:none;transition:none}
.chat-log,.chat-past{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain}
.chat-log{padding:10px 14px;display:flex;flex-direction:column;gap:10px;font-size:13.5px}
.chat-log>*{flex:none}
.chat-log:empty::before{content:"Ask about any figure, card or term on this page. Answers are read-only: Claude looks things up but takes no actions.";color:var(--muted);font-size:12.5px}
.chat-msg.a{overflow-wrap:anywhere;line-height:1.45}
.chat-msg :is(p,ul,ol,pre,blockquote,.tbl){margin:0 0 8px}.chat-msg .md>:last-child{margin-bottom:0}
.chat-msg :is(ul,ol){padding-left:22px}.chat-msg li{margin:2px 0}.chat-msg li :is(ul,ol){margin:2px 0}
.chat-msg :is(h4,h5){margin:12px 0 4px;font-size:14px;font-weight:650;line-height:1.3;color:var(--ink)}.chat-msg h5{font-size:13px}
.chat-msg .md>:first-child{margin-top:0}
.chat-msg code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--grid);border-radius:4px;padding:1px 4px}
.chat-msg pre{background:var(--grid);border-radius:6px;padding:8px 10px;overflow-x:auto}
.chat-msg pre code{background:none;padding:0;white-space:pre;overflow-wrap:normal}
.chat-msg blockquote{border-left:3px solid var(--ring);padding-left:10px;color:var(--ink2)}
.chat-msg hr{border:0;border-top:1px solid var(--grid);margin:10px 0}
.chat-msg a{color:var(--s1);text-decoration:underline}
.chat-msg .tbl{overflow-x:auto}.chat-msg table{border-collapse:collapse;font-size:12.5px;width:auto}
.chat-msg :is(th,td){border:1px solid var(--grid);padding:4px 8px;text-align:left;vertical-align:top;white-space:normal;overflow-wrap:normal}
.chat-msg th{font-size:inherit;font-weight:600;color:var(--ink);letter-spacing:0;text-transform:none;cursor:default;user-select:text}
.chat-chart{margin:4px 0 10px;border:1px solid var(--grid);border-radius:6px;padding:8px 10px}
.chat-chart figcaption{font-size:12.5px;font-weight:600;color:var(--ink);margin-bottom:6px}
.chat-drawing{color:var(--muted);font-size:12px;font-style:italic}.tip{z-index:16}
.card.chat-about{outline:2px solid var(--s1);outline-offset:2px}
.chat-bar.about{width:min(680px,calc(100vw - 24px));border-color:var(--s1)}
.chat-work{display:flex;align-items:center;gap:8px;min-height:20px;margin-top:4px}
.chat-dots{display:inline-flex;gap:4px}
.chat-dots i{width:6px;height:6px;border-radius:50%;background:var(--s1);animation:fa-chat-dot 1.2s infinite ease-in-out}
.chat-dots i:nth-child(2){animation-delay:.2s}.chat-dots i:nth-child(3){animation-delay:.4s}
@keyframes fa-chat-dot{0%,70%,100%{opacity:.25;transform:none}35%{opacity:1;transform:translateY(-3px)}}
.chat-build{font-size:12px;color:var(--warn);margin:0}
.chat-past{padding:6px 8px;font-size:13px}.chat-past>p{color:var(--muted);margin:8px 6px;font-size:12.5px}
.chat-row{display:flex;align-items:center;gap:4px;border-bottom:1px solid var(--grid)}.chat-row:last-child{border-bottom:0}
.chat-row button{font:inherit;color:var(--ink);background:transparent;border:0;border-radius:6px;padding:7px 6px;cursor:pointer}
.chat-row button:hover,.chat-row button:focus-visible{background:var(--grid)}
.chat-row .go{flex:1;min-width:0;text-align:left}.chat-row .go b{display:block;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chat-row .go small{color:var(--muted);font-size:11.5px}.chat-row .del{color:var(--muted);font-size:12px}
.chat-msg.q{align-self:flex-end;max-width:85%;background:color-mix(in oklab,var(--s1) 12%,var(--surface));border:1px solid color-mix(in oklab,var(--s1) 30%,var(--ring));
 border-radius:10px 10px 2px 10px;padding:6px 10px;white-space:pre-wrap}
.chat-msg.q .about{display:block;font-size:11px;color:var(--muted);white-space:normal}
.chat-msg .note{font-size:12px;color:var(--warn);margin:0 0 4px}
.chat-msg .status{font-size:12px;color:var(--muted);font-style:italic}
.chat-msg .err{color:var(--down);font-size:12.5px}
.chat-foot{display:flex;justify-content:flex-end;padding:0 10px 8px}
.chat-foot button{font:inherit;font-size:12px;border:1px solid var(--down);color:var(--down);background:var(--surface);border-radius:999px;padding:3px 12px;cursor:pointer}
@media (max-width:600px){.chat-bar,.chat-bar:hover,.chat-bar:focus-within,.chat-bar.open{left:8px;right:8px;width:auto;transform:none;bottom:8px}
 .chat-panel{left:0;right:0;width:auto;transform:none;bottom:56px;border-radius:8px 8px 0 0;max-height:70vh;animation:none}
 .chat-head{cursor:default;touch-action:auto}#chat-move{display:none}}
@media (prefers-reduced-motion: reduce){.chat-panel{animation:none}.chat-dots i{animation:none;opacity:.7}.chat-bar{transition:none}}
"""

CHAT_HTML = (
    '<div class="chat-panel" id="chat-panel" role="dialog" aria-label="Ask Claude" hidden>'
    '<div class="chat-head"><span class="t">Ask Claude</span>'
    '<span class="chat-ctx" hidden><span id="chat-about"></span><button type="button" id="chat-unabout" aria-label="Clear the card">×</button></span>'
    '<span class="sp"></span><button type="button" id="chat-past-btn" aria-expanded="false" aria-controls="chat-past">Past chats</button>'
    '<button type="button" id="chat-new">New chat</button>'
    '<button type="button" id="chat-move" title="Drag the title bar to move the chat; arrow keys on this button nudge it">Detach</button>'
    '<button type="button" id="chat-close" aria-label="Close">×</button></div>'
    '<div class="chat-log" id="chat-log" aria-live="polite"></div>'
    '<div class="chat-past" id="chat-past" hidden></div>'
    '<div class="chat-foot"><button type="button" id="chat-stop" hidden>Stop</button></div></div>'
    '<div class="chat-bar" id="chat-bar"><textarea id="chat-input" rows="1" maxlength="4000" '
    'placeholder="Ask Claude about this page" aria-label="Ask Claude about this page"></textarea>'
    '<button type="button" id="chat-send">Ask</button></div>'
)

# Cards whose heading is not an <h2>: the chat names them by this title, on the page and to Claude.
CHAT_NAMED_CARDS = {"summary-card": "Headline analysis"}

CHAT_JS = r"""
(() => {
  const C = window.LIVE_CONFIG || {}, url = C.chat_url, $ = id => document.getElementById(id);
  const bar = $('chat-bar'), input = $('chat-input'), panel = $('chat-panel'), log = $('chat-log'), stopBtn = $('chat-stop'),
    about = $('chat-about'), ctx = about && about.parentElement, sendBtn = $('chat-send'),
    past = $('chat-past'), pastBtn = $('chat-past-btn'), newBtn = $('chat-new'), moveBtn = $('chat-move'), head = panel && panel.querySelector('.chat-head');
  if (!url || !bar || !panel) return;
  const ON = 'Ask Claude about this page', READ = 'This chat is read-only. Start a new chat to ask.', OFF = 'Chat is off while the live server is off';
  const NOTE = "Answering from the page's data; the session that built it could not be resumed.";
  const KEY = 'fa-chat:' + url;
  // The chat on screen: its id, the page build it is about, and msgs, {q, about} questions and {a, note, error, status,
  // open} answers (open while Claude works). Kept per page and build so a reload keeps it; the server keeps every chat.
  const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
  const blank = () => ({id: newId(), build: C.built_at, expired: false, msgs: []});
  let chat = blank(), card = null, busy = false, off = false, reader = null;
  try { const kept = JSON.parse(sessionStorage.getItem(KEY) || 'null');
    if (kept && kept.seen === C.built_at && kept.chat && Array.isArray(kept.chat.msgs)) chat = kept.chat; } catch (err) { /* start afresh */ }
  chat.msgs.forEach(m => { if (m.open) { m.open = false; m.status = null; m.error = 'The page was closed or reloaded before this answer finished.'; } });
  const save = () => { try { sessionStorage.setItem(KEY, JSON.stringify({seen: C.built_at, chat})); } catch (err) { /* storage full or off */ } };
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  // Markdown, built as DOM nodes: nothing in an answer becomes markup, images are not loaded, and only http(s) links are links.
  const INLINE = new RegExp([
    /\\([\\`*_{}[\]()#+\-.!|~>$])/,                                                    // 1 an escaped character
    /(`+)([\s\S]*?[^`])\2(?!`)/,                                                       // 2,3 code
    /!?\[([^\]\n]+)\]\(\s*((?:[^\s()<>]|\([^\s()]*\))+)(?:\s+"[^"\n]*")?\s*\)/,        // 4,5 a link
    /\*\*\*(?=\S)([\s\S]*?\S)\*\*\*/, /\*\*(?=\S)([\s\S]*?\S)\*\*/, /(?<!\w)__(?=\S)([\s\S]*?\S)__(?!\w)/,   // 6, 7, 8 bold
    /~~(?=\S)([\s\S]*?\S)~~/,                                                          // 9 struck out
    /\*(?=[^\s*])([\s\S]*?[^\s*])\*(?!\*)/, /(?<!\w)_(?=[^\s_])([\s\S]*?[^\s_])_(?!\w)/,   // 10, 11 italic
    /(https?:\/\/[^\s<>"`]*[^\s<>"`.,;:!?)\]'*_])/].map(r => r.source).join('|'), 'g');   // 12 a bare address
  const link = (href, fill) => { const a = el('a'); a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.title = href; fill(a); return a; };
  const plain = (parent, text) => text.split('\n').forEach((t, i) => { if (i) parent.append(el('br')); if (t) parent.append(t); });
  const inline = (parent, text) => { let at = 0; const wrap = (tag, t) => { const n = el(tag); inline(n, t); return n; };
    for (const m of text.matchAll(INLINE)) { plain(parent, text.slice(at, m.index)); at = m.index + m[0].length;
      if (m[1]) parent.append(m[1]);
      else if (m[2]) parent.append(el('code', null, m[3].replace(/\n/g, ' ').trim()));
      else if (m[4]) { if (/^https?:\/\//i.test(m[5])) parent.append(link(m[5], a => inline(a, m[4]))); else inline(parent, m[4]); }
      else if (m[6]) { const b = el('strong'); b.append(wrap('em', m[6])); parent.append(b); }
      else if (m[7] || m[8]) parent.append(wrap('strong', m[7] || m[8]));
      else if (m[9]) parent.append(wrap('del', m[9]));
      else if (m[10] || m[11]) parent.append(wrap('em', m[10] || m[11]));
      else parent.append(link(m[12], a => a.append(m[12]))); }
    plain(parent, text.slice(at)); };
  // Charts: a ```chart block carries data only (CHART_HINT in live/chat.py says how it is written), and the page draws it
  // with the same functions as its own charts. A block that breaks a rule here stays a code block.
  const fin = v => typeof v === 'number' && Number.isFinite(v), must = ok => { if (!ok) throw new Error('not a chart'); };
  const list = (v, lo, hi) => { must(Array.isArray(v) && v.length >= lo && v.length <= hi); return v; };
  const label = v => { const s = (fin(v) ? String(v) : typeof v === 'string' ? v : '').trim().slice(0, 60); must(s); return s; };
  const FMT = {percent: v => FA.num(v, Math.abs(v) < 10 ? 2 : 1) + '%', usd: v => FA.money(v, Math.abs(v) < 1000 ? 2 : 0),
    number: v => v.toLocaleString('en-US', {maximumFractionDigits: Math.abs(v) < 10 ? 3 : 1})};
  const day = x => { must(typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x)); const t = Date.parse(x);
    must(fin(t) && new Date(t).toISOString().slice(0, 10) === x); return t; };
  const pairs = items => items.map(p => { list(p, 2, 2); must(fin(p[1])); return {label: label(p[0]), value: p[1]}; });
  const DRAW = {
    line: (box, s, fmt, width) => { const series = list(s.series, 1, 8), bands = list(s.bands || [], 0, 4), rows = [...series, ...bands].map(r => { must(r); return list(r.points, 2, 400); });
      const xIsDate = typeof (rows[0][0] || [])[0] === 'string';
      const read = (pts, n) => pts.map(p => { list(p, n, n); const x = xIsDate ? day(p[0]) : p[0]; must(fin(x));
        const ys = p.slice(1); must(ys.every(y => y === null || fin(y))); return [x, ...ys]; }).sort((a, b) => a[0] - b[0]);
      const lines = series.map(r => { const points = read(r.points, 2); must(points.filter(p => p[1] !== null).length > 1); return {name: label(r.name), points, area: s.area === true}; });
      const shades = bands.map((b, i) => { const pts = read(b.points, 3), name = label(b.name);
        return {name, legend: name, color: FA.S[(series.length + i) % 8], lo: pts.map(p => [p[0], p[1]]), hi: pts.map(p => [p[0], p[2]])}; });
      const xs = [...lines.flatMap(l => l.points), ...shades.flatMap(b => b.lo)].map(p => p[0]), span = Math.max(...xs) - Math.min(...xs); must(span > 0);
      const near = xIsDate && span < 150 * 864e5;   // months alone would repeat: name the day
      const at = [...new Set(xs)].sort((a, b) => a - b), every = Math.ceil(at.length / 6);   // short spans: labels sit on the data's own days
      FA.lines(box, {xTicks: near ? at.filter((_, i) => i % every === 0) : undefined, series: lines, bands: shades, xIsDate, yFmt: fmt, zeroLine: s.zero === true, logY: s.log === true, endLabels: false, right: 28, width, height: 230,
        xFmt: near ? x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', timeZone: 'UTC'}) : xIsDate ? undefined : x => FMT.number(x),
        tipFmt: near ? x => new Date(x).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'}) : undefined, aria: s.title});
      if (lines.length === 1) return [s.title === lines[0].name ? '' : lines[0].name, ...shades.map(b => 'shaded: ' + b.name)]; },
    bar: (box, s, fmt) => FA.bars(box, pairs(list(s.items, 1, 30)).map(p => ({label: p.label, share: p.value, text: fmt(p.value), color: p.value < 0 ? 'var(--down)' : FA.S[0]}))),
    donut: (box, s, fmt) => { const parts = pairs(list(s.items, 2, 8)); must(parts.every(p => p.value >= 0) && parts.filter(p => p.value > 0).length > 1); FA.donut(box, parts, '', fmt); },
    heatmap: (box, s, fmt) => { const rows = list(s.rows, 1, 20).map(label), cols = list(s.cols, 1, 20).map(label), values = list(s.values, rows.length, rows.length);
      values.forEach(r => must(list(r, cols.length, cols.length).every(v => v === null || fin(v)))); must(values.flat().some(fin));
      FA.heatmap(box, {rows, cols, values, fmt, diverging: s.diverging === true}); }};
  const figure = text => { try { const s = JSON.parse(text); must(s && Object.hasOwn(DRAW, s.type)); const title = label(s.title);
      must(s.format === undefined || Object.hasOwn(FMT, s.format)); const n = el('figure', 'chat-chart'), box = el('div');
      const extra = DRAW[s.type](box, {...s, title}, FMT[s.format || 'number'], Math.max(320, Math.min(620, (log.clientWidth || 600) - 52))) || [];
      n.setAttribute('aria-label', title); n.append(el('figcaption', null, [title, ...extra.filter(Boolean)].join(' · ')), box); return n;
    } catch (err) { return null; } };
  // While an answer streams it is redrawn at every word; a chart already drawn is moved, not drawn again.
  let ink = {open: false, had: new Map(), has: new Map()};
  const chart = text => { let k = text; while (ink.has.has(k)) k += '\n'; const n = ink.had.has(k) ? ink.had.get(k) : figure(text); ink.has.set(k, n); return n; };
  const FENCE = /^\s{0,3}(`{3,}|~{3,})/, HEAD = /^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$/, RULE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/, QUOTE = /^ {0,3}>\s?/,
    ITEM = /^(\s*)([-*+•]|\d{1,9}[.)])(\s+)(.*)$/, DELIM = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
  const cells = l => l.trim().replace(/^\|/, '').replace(/(?<!\\)\|$/, '').split(/(?<!\\)\|/).map(c => c.trim());
  const isTable = (ls, i) => ls[i].includes('|') && i + 1 < ls.length && ls[i + 1].includes('-') && DELIM.test(ls[i + 1])
    && cells(ls[i]).length === cells(ls[i + 1]).length;
  const starts = (ls, i) => { const l = ls[i], it = ITEM.exec(l);   // a line that ends the paragraph above it
    return FENCE.test(l) || HEAD.test(l) || RULE.test(l) || QUOTE.test(l) || isTable(ls, i) || !!(it && (!/\d/.test(it[2]) || parseInt(it[2], 10) === 1)); };
  const indent = l => /^\s*/.exec(l)[0].length;
  const blocks = (parent, ls, depth) => { let i = 0;
    while (i < ls.length) { const l = ls[i]; let m;
      if (!l.trim()) { i++; continue; }
      if ((m = FENCE.exec(l))) { const code = [], end = new RegExp('^\\s{0,3}' + m[1][0] + '{' + m[1].length + ',}\\s*$');
        for (i++; i < ls.length && !end.test(ls[i]); i++) code.push(ls[i]);
        const shut = i++ < ls.length;
        if (/^chart$/i.test(l.slice(m[0].length).trim())) {
          if (!shut && ink.open) { parent.append(el('p', 'chat-drawing', 'Drawing a chart…')); continue; }
          const n = chart(code.join('\n')); if (n) { parent.append(n); continue; } }
        const pre = el('pre'); pre.append(el('code', null, code.join('\n'))); parent.append(pre); continue; }
      if ((m = HEAD.exec(l))) { const h = el(m[1].length < 3 ? 'h4' : 'h5'); inline(h, m[2]); parent.append(h); i++; continue; }
      if (RULE.test(l)) { parent.append(el('hr')); i++; continue; }
      if (depth < 8 && QUOTE.test(l)) { const inner = []; while (i < ls.length && QUOTE.test(ls[i])) inner.push(ls[i++].replace(QUOTE, ''));
        const q = el('blockquote'); blocks(q, inner, depth + 1); parent.append(q); continue; }
      if (isTable(ls, i)) { const names = cells(l), align = cells(ls[i + 1]).map(c => /^:-+:$/.test(c) ? 'center' : /-:$/.test(c) ? 'right' : '');
        const t = el('table'), thead = el('thead'), tbody = el('tbody'), box = el('div', 'tbl');
        const row = (tag, vals) => { const tr = el('tr'); names.forEach((_, k) => { const c = el(tag); if (align[k]) c.style.textAlign = align[k];
          inline(c, (vals[k] || '').replace(/\\\|/g, '|')); tr.append(c); }); return tr; };
        thead.append(row('th', names)); for (i += 2; i < ls.length && ls[i].trim() && ls[i].includes('|'); i++) tbody.append(row('td', cells(ls[i])));
        t.append(thead, tbody); box.append(t); parent.append(box); continue; }
      if (depth < 8 && (m = ITEM.exec(l))) { const base = m[1].length, num = /\d/.test(m[2]), list = el(num ? 'ol' : 'ul');
        if (num && parseInt(m[2], 10) !== 1) list.start = parseInt(m[2], 10);
        while (i < ls.length && (m = ITEM.exec(ls[i])) && /\d/.test(m[2]) === num && m[1].length <= base + 1 && !RULE.test(ls[i])) {
          const body = [m[4]], pad = m[1].length + m[2].length + Math.min(m[3].length, 4);
          for (i++; i < ls.length; i++) { const x = ls[i];
            if (!x.trim()) { let n = i + 1; while (n < ls.length && !ls[n].trim()) n++;
              if (n < ls.length && indent(ls[n]) > base + 1) { body.push(''); continue; }
              if (n < ls.length && ITEM.test(ls[n])) i = n;   // a gap between two items of the same list
              break; }
            if (indent(x) <= base + 1 && (ITEM.test(x) || starts(ls, i))) break;
            body.push(x.slice(Math.min(indent(x), pad))); }
          const li = el('li'); blocks(li, body, depth + 1); list.append(li); }
        parent.append(list); continue; }
      const text = [l.trim()]; for (i++; i < ls.length && ls[i].trim() && !starts(ls, i); i++) text.push(ls[i].trim());
      const p = parent.tagName === 'LI' && !parent.childNodes.length ? parent : el('p');   // an item's first line needs no paragraph
      inline(p, text.join('\n')); if (p !== parent) parent.append(p); } };
  const md = (parent, text) => blocks(parent, text.replace(/\r/g, '').replace(/\t/g, '    ').split('\n'), 0);
  const when = iso => { const d = new Date(iso); return isNaN(d) ? 'an earlier time'
    : d.toLocaleString(undefined, {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}); };
  // An answer's text is redrawn as it streams, but its dots stay in place, so their animation never restarts.
  const fill = (n, m) => { const [body, work] = n.children, parts = el('div');
    if (m.note) parts.append(el('p', 'note', m.note));
    if (m.a) { ink = {open: m.open, had: n.charts || new Map(), has: new Map()}; md(parts, m.a); n.charts = ink.has; }
    if (m.error) parts.append(el('p', 'err', m.error));
    body.replaceChildren(...parts.childNodes); work.hidden = !m.open; work.lastChild.textContent = m.status || ''; };
  const view = m => { const n = el('div', 'chat-msg ' + ('q' in m ? 'q' : 'a'));
    if ('q' in m) { if (m.about) n.append(el('span', 'about', 'About: ' + m.about)); n.append(document.createTextNode(m.q)); return n; }
    const work = el('div', 'chat-work'), dots = el('span', 'chat-dots'); dots.setAttribute('role', 'img'); dots.setAttribute('aria-label', 'Claude is working');
    dots.append(el('i'), el('i'), el('i')); work.append(dots, el('span', 'status')); n.append(el('div', 'md'), work); fill(n, m); return n; };
  const older = () => chat.build !== C.built_at;
  const draw = () => { const rows = chat.msgs.map(view);
    if (older()) rows.unshift(el('p', 'chat-build', `From the page built ${when(chat.build)}. Its answers use that build's figures.`
      + (chat.expired ? " Claude no longer has this chat's session, so it can only be read." : '')));
    log.replaceChildren(...rows); log.scrollTop = log.scrollHeight; };
  const redrawLast = () => { const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 40;   // unless scrolled up to read
    fill(log.lastElementChild, chat.msgs[chat.msgs.length - 1]); if (follow) log.scrollTop = log.scrollHeight; };
  const sync = () => { const shut = off || chat.expired;
    input.disabled = shut; sendBtn.disabled = shut || busy;
    // the question box itself says what it will ask about: a card or tile that was double-clicked
    const t = shut ? null : subjectOf(card), hint = t ? `Ask a question about “${t.length > 48 ? t.slice(0, 47).trim() + '…' : t}”` : ON;
    input.placeholder = off ? OFF : chat.expired ? READ : hint; input.setAttribute('aria-label', hint); bar.classList.toggle('about', !!t);
    newBtn.disabled = busy; pastBtn.disabled = busy || off; log.setAttribute('aria-busy', String(busy));
    bar.classList.toggle('off', off); bar.title = off ? OFF : ''; stopBtn.hidden = !busy;
    bar.classList.toggle('open', !panel.hidden); };
  // A card's title is its first heading's own text, as the server reads it from the page as built: without the ⓘ
  // button, the chips the live layer adds, or the " · report of …" a draw appends.
  const NAMES = C.chat_names || {};
  // A stat tile is asked about by its label, sent as "tile:<label>"; tiles are drawn after load, so the server cannot name them.
  const TILE = 'tile:', tileLabel = k => k.textContent.split(/\s+/).join(' ').trim();
  const titleOf = c => { if (c && NAMES[c.id]) return NAMES[c.id];
    const h = c && (c.querySelector(':scope > h2') || c.querySelector('h2, h3')); if (!h) return null; const t = h.cloneNode(true);
    t.querySelectorAll('button, .live-chip, .static-chip').forEach(x => x.remove()); return t.textContent.split(' · ')[0].trim() || null; };
  // A card with no id, or drawn after load (data-drawn), is unknown to the server and is sent as "card:<title>".
  const CARD = 'card:', keyOf = c => { if (c.id && !('drawn' in c.dataset)) return c.id; const t = titleOf(c); return t && CARD + t; };
  const subjectOf = id => { if (!id) return null; for (const p of [TILE, CARD]) if (id.startsWith(p)) return id.slice(p.length) || null;
    const c = document.getElementById(id); return c && c.classList.contains('card') ? titleOf(c) : null; };
  // The card in question is outlined on the page, named in the panel's title bar and named in the question box.
  const setCard = (id, node) => { const t = subjectOf(id);
    card = t ? id : null; about.textContent = t ? 'About: ' + t : ''; ctx.hidden = !t;
    document.querySelectorAll('.card.chat-about').forEach(c => c.classList.remove('chat-about'));
    const c = t && (node || document.getElementById(id)); if (c && c.classList.contains('card')) c.classList.add('chat-about'); sync(); };
  const grow = () => { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 132) + 'px'; };
  // Floating: the panel sits where it was dragged and holds the question box; docked, both sit at the bottom of the page.
  const FLOAT = 'fa-chat-float', narrow = matchMedia('(max-width:600px)'), clamp = (v, lo, hi) => Math.max(lo, Math.min(v, Math.max(lo, hi)));
  let pos = {on: false, x: null, y: null, w: 440, h: 460};
  try { const kept = JSON.parse(localStorage.getItem(FLOAT) || 'null');
    if (kept && [kept.x, kept.y, kept.w, kept.h].every(Number.isFinite)) pos = {on: !!kept.on, x: kept.x, y: kept.y, w: kept.w, h: kept.h}; } catch (err) { /* docked */ }
  const floating = () => panel.classList.contains('float') && !panel.hidden;
  const keepSize = () => { if (floating()) { pos.w = panel.offsetWidth; pos.h = panel.offsetHeight; } };   // the corner may have been dragged
  const keepPos = () => { keepSize(); try { localStorage.setItem(FLOAT, JSON.stringify(pos)); } catch (err) { /* storage off */ } };
  const place = () => { const on = pos.on && !narrow.matches, home = on && !panel.hidden ? panel : document.body, st = panel.style;
    panel.classList.toggle('float', on); moveBtn.textContent = on ? 'Dock' : 'Detach';
    if (bar.parentElement !== home) { const typing = document.activeElement === input; home.append(bar); if (typing && !panel.hidden) input.focus(); }
    if (!on) { st.left = st.top = st.width = st.height = ''; return; }
    const w = clamp(pos.w, 340, innerWidth - 16), h = clamp(pos.h, 240, innerHeight - 16);
    if (pos.x === null) { pos.x = innerWidth - w - 16; pos.y = innerHeight - h - 16; }
    pos.x = clamp(pos.x, 8, innerWidth - w - 8); pos.y = clamp(pos.y, 8, innerHeight - h - 8);
    st.left = pos.x + 'px'; st.top = pos.y + 'px'; st.width = w + 'px'; st.height = h + 'px'; };
  let drag = null;
  head.addEventListener('pointerdown', e => { if (e.button || narrow.matches || e.target.closest('button')) return;
    const r = panel.getBoundingClientRect(); keepSize(); drag = {x: e.clientX, y: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top, w: r.width, moving: false};
    try { head.setPointerCapture(e.pointerId); } catch (err) { /* a pointer that already lifted */ } });
  head.addEventListener('pointermove', e => { if (!drag) return;
    if (!drag.moving) { if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return;
      drag.moving = true; panel.classList.add('moving');
      if (!pos.on) { pos.on = true; drag.dx *= clamp(pos.w, 340, innerWidth - 16) / drag.w; } }   // it narrows as it leaves the dock: stay under the pointer
    pos.x = e.clientX - drag.dx; pos.y = e.clientY - drag.dy; place(); });
  const drop = () => { if (drag && drag.moving) keepPos(); drag = null; panel.classList.remove('moving'); };
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(t => head.addEventListener(t, drop));
  moveBtn.addEventListener('click', () => { keepSize(); pos.on = !pos.on; place(); keepPos(); });
  moveBtn.addEventListener('keydown', e => { const d = {ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24]}[e.key];
    if (!d || !floating()) return; e.preventDefault(); keepSize(); pos.x += d[0]; pos.y += d[1]; place(); keepPos(); });
  addEventListener('resize', () => { keepSize(); place(); });
  addEventListener('pagehide', () => { if (floating()) keepPos(); });
  // Past chats: every saved chat of this page, from any build, in place of the conversation.
  let asked = 0;   // the latest list or chat request; an earlier one's reply is dropped
  const shutPast = () => { asked++; past.hidden = true; log.hidden = false; pastBtn.textContent = 'Past chats'; pastBtn.setAttribute('aria-expanded', 'false'); };
  const start = c => { chat = c; shutPast(); save(); draw(); sync(); };
  const say = text => past.replaceChildren(el('p', null, text));
  const get = async (path, o) => { const res = await fetch(path, o); if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); };
  const one = id => url + '&id=' + encodeURIComponent(id);
  const load = async id => { const mine = ++asked;
    try { const c = await get(one(id)); if (mine !== asked) return;
      setCard(null); start({id: c.id, build: c.build, expired: !!c.expired, msgs: c.msgs}); if (!input.disabled) input.focus(); }
    catch (err) { if (mine === asked) say('Could not open that chat.'); } };
  const rowOf = c => { const n = el('div', 'chat-row'), go = el('button', 'go'), del = el('button', 'del', '×'), title = c.title || 'Untitled chat';
    go.type = del.type = 'button'; go.append(el('b', null, title), el('small', null, when(c.updated) + ` · ${c.questions} question${c.questions === 1 ? '' : 's'}`
      + (c.id === chat.id ? ' · open now' : '') + (c.build !== C.built_at ? ` · page built ${when(c.build)}` : '') + (c.expired ? ' · read-only' : '')));
    go.title = title; go.addEventListener('click', () => load(c.id));
    del.setAttribute('aria-label', 'Delete chat: ' + title); del.title = 'Delete this chat';
    del.addEventListener('blur', () => { del.textContent = '×'; });
    del.addEventListener('click', async () => { if (del.textContent === '×') { del.textContent = 'Delete?'; return; }   // a second click deletes
      try { await get(one(c.id), {method: 'DELETE', headers: {'Content-Type': 'application/json'}}); } catch (err) { say('Could not delete that chat.'); return; }
      if (c.id === chat.id) { chat = blank(); save(); draw(); sync(); }
      n.remove(); if (!past.children.length) say('No past chats on this page yet.'); });
    n.append(go, del); return n; };
  const showPast = async () => { const mine = ++asked; past.hidden = false; log.hidden = true; pastBtn.textContent = 'Back'; pastBtn.setAttribute('aria-expanded', 'true'); say('Loading…');
    try { const {chats} = await get(url); if (mine !== asked) return;
      if (chats.length) past.replaceChildren(...chats.map(rowOf)); else say('No past chats on this page yet.'); }
    catch (err) { if (mine === asked) say('Could not load past chats.'); } };
  const open = (id, node) => { if (id !== undefined) { if (id && !busy && older()) chat = blank();   // the card is this build's, not the old chat's
      setCard(id, node); shutPast(); }
    panel.hidden = false; place(); draw(); sync(); if (!input.disabled) input.focus(); };
  // A double-click that selected a word keeps it selected to copy: the card is only made ready in the question box.
  const ready = (id, node) => { if (!busy && older()) { if (!panel.hidden) return; chat = blank(); draw(); } setCard(id, node); };
  const close = () => { if (floating()) keepPos(); panel.hidden = true; shutPast(); place(); sync(); };
  const fail = status => ({409: 'A question is already running for this page. Wait for it, or press Stop.',
    413: 'That question is over 4,000 characters. Shorten it and ask again.',
    403: 'The live server refused the question.', 404: `The live server no longer has this page. Run ${C.rerun || 'the brief'} again.`})[status]
    || `The live server could not answer (HTTP ${status}).`;
  const send = async text => { text = (text || '').trim(); if (!text || busy || off || chat.expired) return;
    const msgs = chat.msgs; msgs.push({q: text, about: subjectOf(card)});
    const ans = {a: '', note: null, error: null, status: null, open: true}; msgs.push(ans);
    busy = true; shutPast(); panel.hidden = false; place(); draw(); sync(); save();
    let ended = false;
    const end = () => { ended = true; ans.status = null; ans.open = false; };
    try {
      const res = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question: text, card, chat: chat.id})});
      if (!res.ok || !res.body) { end(); ans.error = fail(res.status); }
      else {
        reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
        const handle = ev => { if (!ev || typeof ev !== 'object') return;
          if (ev.type === 'text') { ans.a += String(ev.text || ''); ans.status = null; }
          else if (ev.type === 'status') { const t = String(ev.text || ''); if (t === NOTE) ans.note = NOTE; else ans.status = t; }
          else if (ev.type === 'done') { end(); if (ev.mode === 'page' && !ans.note && !msgs.slice(0, -1).some(m => m.note)) ans.note = NOTE; }
          else if (ev.type === 'error') { end(); ans.error = String(ev.message || 'The answer failed.'); if (ev.expired) chat.expired = true; }
          redrawLast(); save(); };
        for (;;) { const {done, value} = await reader.read(); if (value) buf += dec.decode(value, {stream: true});
          let i; while ((i = buf.indexOf('\n\n')) >= 0) { const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
            const data = chunk.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).replace(/^ /, '')).join('\n');
            if (data) { try { handle(JSON.parse(data)); } catch (err) { /* not an event */ } } }
          if (done) break; }
        if (!ended) { end(); ans.error = 'The answer ended early.'; }
      }
    } catch (err) { end(); if (!ans.error) ans.error = 'Could not reach the live server.'; }
    reader = null; busy = false; redrawLast(); sync(); save(); };
  const stop = async () => { if (!busy) return; const r = reader;
    try { const res = await fetch(url, {method: 'DELETE', headers: {'Content-Type': 'application/json'}});
      if (!res.ok && r) r.cancel(); } catch (err) { if (r) r.cancel(); } };
  const ask = () => { if (off || busy || chat.expired) return; const t = input.value; if (!t.trim()) return; input.value = ''; grow(); return send(t); };
  input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); } });
  input.addEventListener('input', grow);
  // the panel opens with the question box, so Past chats is in reach before the first question
  ['focus', 'click'].forEach(t => input.addEventListener(t, () => { if (panel.hidden) open(); }));
  sendBtn.addEventListener('click', ask);
  stopBtn.addEventListener('click', stop);
  $('chat-close').addEventListener('click', close);
  $('chat-unabout').addEventListener('click', () => { setCard(null); input.focus(); });
  newBtn.addEventListener('click', () => { if (busy) return; setCard(null); start(blank()); if (!input.disabled) input.focus(); });
  pastBtn.addEventListener('click', () => { if (past.hidden) showPast(); else shutPast(); });
  // Esc closes the panel and keeps the conversation; an open chart or modal takes Esc first.
  // With the panel closed, Esc drops the card the question box was ready to ask about.
  document.addEventListener('keydown', e => { if (e.key !== 'Escape' || FA.overlayOpen()) return; if (!panel.hidden) close(); else if (card) setCard(null); });
  // A double-click on a card or a stat tile opens the panel about it: its heading always, and anywhere else in it
  // (background, padding, a chart). If the double-click selected a word or number, the word stays selected to copy and
  // the panel stays as it was; the question box alone says it is ready to ask about the card.
  // Each heading's tooltip says so.
  const HEADS = '.card > h2, #summary-card .summary-head, #tiles .tile .k';
  const headOf = t => { const h = t.closest(HEADS); if (!h) return null;
    if (h.matches('#tiles .tile .k')) { const l = tileLabel(h); return l ? {h, id: TILE + l, tip: 'Double-click to ask Claude about this tile'} : null; }
    const c = h.closest('.card'); return c && keyOf(c) ? {h, node: c, id: keyOf(c), tip: 'Double-click to ask Claude about this card'} : null; };
  document.addEventListener('mouseover', e => { const t = e.target instanceof Element ? e.target : null, x = t && headOf(t);
    if (x && !x.h.title) x.h.title = x.tip; });
  document.querySelectorAll('.card > h2, #summary-card .summary-head').forEach(h => { const x = headOf(h); if (x && !h.title) h.title = x.tip; });
  document.addEventListener('dblclick', e => { const t = e.target instanceof Element ? e.target : e.target && e.target.parentElement;
    if (!t || off || FA.overlayOpen()) return;
    if (t.closest('input, textarea, select, button, a, [contenteditable]:not([contenteditable=false]), #chat-panel, #chat-bar, .overlay, .tour-card')) return;
    const x = headOf(t); if (x) return open(x.id, x.node);
    const go = (getSelection() || '').toString().trim() ? ready : open;
    const tile = t.closest('#tiles .tile'), k = tile && tile.querySelector('.k'), l = k && tileLabel(k);
    if (l) return go(TILE + l);
    const c = t.closest('.card'), id = c && keyOf(c); if (id) go(id, c); });
  const goOff = () => { off = true; sync(); };
  document.addEventListener('fa:server-gone', goOff);
  if (window.LIVE_GONE) off = true;
  window.CHAT = {open: id => open(id === undefined ? null : id), send};
  draw(); sync();
})();
"""


def live_document(fragment: str, *, stream_url: str, built_at: str, holdings_as_of: str | None, every: int = 15,
                  chat_url: str | None = None, arrange: bool = True, rerun: str | None = None) -> str:
    """``standalone(fragment)`` with the live layer: a status bar and ``LIVE_JS``, before ``</body>``.

    ``stream_url`` is the page's server-sent events stream; ``built_at`` and ``holdings_as_of`` are
    ISO times the bar and the headline card show in the viewer's time zone; ``every`` is the session poll in seconds,
    which the Live chips' hover text names. ``chat_url`` is the page's chat route; given, the page gains the chat bar
    and panel (``CHAT_CSS``, ``CHAT_HTML``, ``CHAT_JS``). ``arrange`` regroups the cards on the first event (the market
    and brief layouts); ``rerun`` names what to run again in the frozen banner and the "server stopped" line.
    """
    doc = standalone(fragment)
    conf = {"stream_url": stream_url, "built_at": built_at, "holdings_as_of": holdings_as_of, "every": every}
    if not arrange:
        conf["arrange"] = False
    if rerun:
        conf["rerun"] = rerun
    if chat_url:
        conf["chat_url"] = chat_url
        conf["chat_names"] = CHAT_NAMED_CARDS
    cfg = json.dumps(conf, separators=(",", ":"))
    cfg = cfg.replace("<", "\\u003c")
    tail = (
        f"<style>{LIVE_CSS}</style>\n"
        '<div class="live-status" id="live-status" role="status"><span data-k="msg"></span>'
        '<span data-k="upd" hidden></span><span data-k="hold"></span><span data-k="banner" hidden></span></div>\n'
        f"<script>window.LIVE_CONFIG = {cfg};</script>\n<script>{LIVE_JS}</script>\n"
    )
    if chat_url:
        tail += f"<style>{CHAT_CSS}</style>\n{CHAT_HTML}\n<script>{CHAT_JS}</script>\n"
    # <html data-live> tells the page's own first draw, which runs before the tail, that prices will move
    doc = doc.replace('<html lang="en">', '<html lang="en" data-live>', 1)
    i = doc.rfind("</body>")
    return doc[:i] + tail + doc[i:] if i >= 0 else doc + tail

def write(path: str | Path, html: str) -> Path:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return p

# Second Opinion | Personal Finance

**A principled second opinion on every money decision.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/bshurick/second-opinion/actions/workflows/ci.yml/badge.svg)](https://github.com/bshurick/second-opinion/actions/workflows/ci.yml)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-D97757.svg)](https://claude.com/claude-code)

Second Opinion is a Claude Code plugin for your own finances. It reads the brokerage accounts you connect and the statements you give it, then works through questions about your portfolio, taxes, debt, home, and retirement. It lays out the numbers, the cases for and against, and the risks. It does not tell you to buy, sell, or hold.

> An independent open-source project, not affiliated with Anthropic, SnapTrade, E*Trade, or any brokerage or data provider. Nothing here is financial, tax, or legal advice; see [Safety and disclaimer](#safety-and-disclaimer).

## What you can ask

- "How is my portfolio doing today?"
- "What happens to my portfolio if 2008 repeats?"
- "What's a fair price for COST?"
- "I'm 38 with $400k saved. Am I on track to retire at 60?"
- "I'm moving. Run the numbers on selling my condo versus renting it out."
- "Buy 10 shares of VTI in my E*Trade account." Claude previews the order, and nothing is sent until you approve it.

More in [docs/examples.md](docs/examples.md).

## Install

You need [Claude Code](https://claude.com/claude-code) and Python 3.10+. In Claude Code:

```
/plugin marketplace add bshurick/second-opinion
/plugin install second-opinion@second-opinion
/reload-plugins
```

Then say **"get started with Second Opinion"**. It checks your keys and brokerage connection, then asks every setup question in one form: account roles, how deep research runs by default, your plan and how you invest. It ends with a short guide to common requests. Every question can be skipped and picked up later.

**Brokerage keys are optional.** Research, planning, and learning work without one. To read your own accounts you need a free SnapTrade Personal API key or an E*Trade developer key ([how to get one](docs/connecting-brokerages.md)). Enter keys in your own terminal, never in the chat:

```bash
python3 ~/.claude/plugins/marketplaces/second-opinion/skills/get-started/scripts/configure.py keys
```

Add `--broker etrade` for an E*Trade key.

| To | Do this |
|---|---|
| Update | `claude plugin marketplace update second-opinion`, then `claude plugin update second-opinion@second-opinion`, then restart Claude Code |
| Change a setting | Say "show my settings" or "change a setting" |
| Uninstall | `/plugin uninstall second-opinion@second-opinion` |

Installing from a git checkout, scripted installs, and where settings live are covered in [docs/install.md](docs/install.md) and [docs/configuration.md](docs/configuration.md).

## How it works

- **Your whole picture.** Retirement, real estate, taxes, debt, and the portfolio are one problem. One session can price a rental, size the tax cost of funding it, and rerun the retirement projection.
- **Your actual holdings.** Account answers start from live positions and balances across every brokerage you connect.
- **Numbers from code.** Bundled Python scripts fetch the data and do the math (IRR, VaR, DCF, wash-sale matching, Monte Carlo). Claude runs them and explains the result. The model's own judgment comes in when it reads a statement PDF or receipt, builds scenarios in [deep research](#deep-research), or answers something the scripts do not cover.
- **Analysis, not advice.** The decision is yours. A model can still stray from its instructions, so treat what it says as analysis to check.
- **Local files.** Your keys and records stay in files on your machine. This project has no hosted service and no account of its own; the only server is the page app on your own Mac, reachable at 127.0.0.1 alone. See [what leaves your machine](#what-leaves-your-machine).

## Skills

23 skills, all installed. You do not need to call them by name; ask a question and Claude picks the right one. To call one directly, see [Slash commands](#slash-commands). **key** means a SnapTrade or E*Trade key. **EDGAR** means an SEC contact address in `EDGAR_USER_AGENT`.

| | Skill | What it does | Needs |
|---|---|---|---|
| **Setup** | get-started | First run, settings, extras, repairs | |
| **Accounts** | connect | Link or inspect brokerage connections | key |
| | portfolio-analysis | Daily brief, allocation, concentration, performance against a benchmark | key |
| | dividend-income | Projected income, yields, ex-dates, payer safety | key |
| | risk-analysis | Volatility, beta, drawdown, VaR, crash replays, what-if shocks | key |
| | watchlist | Price and drawdown alerts, checked when you ask or by cron | |
| **History** | statement-import | A local ledger from CSV exports or SnapTrade activity | key |
| | trade-review | Round trips, win rate, buy-and-hold counterfactuals | |
| | trade-journal | Thesis, target, and exit written down and checked before each buy | |
| | tax-aware | Realized gains, wash sales, open lots, estimated tax, harvesting | |
| | spending | Categories, recurring charges, and cash flow from card and bank exports | |
| **Planning** | portfolio-plan | Targets, drift, rebalancing, where a deposit goes, a sleeve for stock picks | key |
| | retirement | Monte Carlo projection, nest egg required, withdrawal rates | key |
| | real-estate | Mortgage, refinance, rent vs buy, rental underwriting, REIT metrics | |
| | personal-finance | Budgeting, cash flow, reminders, debts and payoff order | |
| **Research** | valuation | DCF, dividend discount, multiples, Graham and Buffett intrinsic value | deep mode: EDGAR |
| | fundamental-research | SEC financials, quality checklist, 10-K/10-Q reader, 13F holdings | EDGAR |
| | stock-screener | Seven screens over every US filer, and re-checks of saved picks | EDGAR |
| | options | Chains, implied volatility, expected move, greeks, payoffs | |
| | trading | Price action and technicals, plus order preview, placement, and cancellation | key |
| | market-analysis | Indices, sectors, yields, earnings calendar, market flows | |
| | fixed-income | What bonds earn held to your horizon, and the rate path prices imply | |
| **Learning** | financial-education | One concept at a time with worked numbers, sources, and quizzes | |

`trade-journal` is an extra that is on by default and adds a confirmation step to every buy. `financial-education` and suggested follow-up questions are extras you turn on. Every script behind the skills is listed in [docs/scripts.md](docs/scripts.md).

## Interactive Pages

Skills that produce a report open an interactive page in your browser, with sortable tables, charts, and light and dark themes. By default the page is served by a small app on your Mac (127.0.0.1 only), which adds two things:

- **Chat on the page.** A bar at the bottom lets you ask Claude about the page you are looking at, using your own Claude Code login (claude.ai, or the AWS account your session runs on). Double-click a card to ask about it, and ask for a line, bar, donut or heatmap chart when a picture helps. Drag the panel by its title bar to read what is under it, and open Past chats to read or continue earlier ones.
- **Live prices.** On price-led pages (the portfolio brief, market flows, valuation, picks, trading, options and the rebalancing plan) prices update every 15 seconds during the US session (9:30 to 4:00 Eastern), with real-time E*Trade quotes when connected and delayed Yahoo quotes otherwise. Figures worked out when the page was built, such as the written analysis, model values and planned trades, stay as built and their cards say so.

Card edges show what each card is: green for live figures, grey for fixed ones, blue for Claude's written analysis, and amber for headlines. Outside the session, prices stay at the last close, and the app stops after 30 minutes with no open tab.

Set `pages.mode` to `static` ("change a setting") to publish each page as a private Artifact on your claude.ai account instead, which you can open on any device or share. A run also falls back to the Artifact when the local app fails to start. Deep results whose link is saved (picks, reviews, property cases, tax plans, trade decisions) are always published there too, so the link lasts. When the session has no Artifact tool (a model from another provider, for example), the page is saved as an HTML file and opened in your browser. You can ask for the answer in chat instead.

<b>Sample Portfolio Brief</b>
![Portfolio brief for a sample household](docs/images/portfolio-brief.png)

<details>
<summary><b>More sample pages</b> (a made-up household, rendered from the fixtures in <a href="docs/samples">docs/samples</a>)</summary>

**Market flows**: futures positioning by trader class, sector fund flows, the S&P 500 against its long averages

![Market flows page with invented positioning and prices](docs/images/market-flows.png)

**Risk and stress test**: volatility, beta, drawdown, VaR, crash replays

![Risk and stress test for a sample household](docs/images/risk-analysis.png)

**Valuation**: margin of safety by method, DCF with a growth sensitivity grid; the price and its gap to each estimate tick live

![Valuation page for COST with invented financials](docs/images/valuation.png)

**Retirement projection**: Monte Carlo success odds, nest egg required

![Retirement projection for a sample household](docs/images/retirement.png)

**Rebalancing plan**: drift against bands, contribution routing, tax-aware trade list; holding values, weights and drift tick live, planned trades stay as built

![Rebalancing plan for a sample household](docs/images/rebalancing.png)

**Fixed income**: what a bond fund earns if held, and what a rate move does

![Fixed income page for a sample bond fund](docs/images/fixed-income.png)

**Spending review**: category drill-down, monthly cash flow, what changed

![Spending review for a sample month](docs/images/spending.png)

</details>

## Deep research modes

Two modes go beyond the scripted answers. Research subagents work through filings, primary sources, and the news, so a run takes minutes and uses much more of your Claude usage than an ordinary question.

| Mode | Ask | Subagents |
|---|---|---|
| Deep valuation | *"Do a deep dive on PHM: what has to go right?"* | 8 to 11 |
| Deep picker | *"Find me the best opportunities right now."* | 25 to 35 |

Scripts still do the math and every claim carries a source and date, but the scenarios are the model's judgment. Saved results can be re-checked later without rerunning the research ("how are my picks doing?"). Details, the deep picker's test, and re-checks are in [docs/deep-research.md](docs/deep-research.md).

## Slash commands

Every skill is also a slash command: `/second-opinion:` plus the skill name, as in `/second-opinion:market-analysis`. Add a question after it, or send the command on its own for the skill's default:

| Command on its own | What it does |
|---|---|
| `/second-opinion:portfolio-analysis` | The daily brief |
| `/second-opinion:market-analysis` | The market flows and positioning page |
| `/second-opinion:portfolio-plan` | Your mix and drift against your plan, with no trades |
| `/second-opinion:stock-screener` | Re-checks of your saved picks (the deep picker runs only when you ask for it) |
| `/second-opinion:watchlist` | What moved, and which alerts triggered |
| `/second-opinion:dividend-income` | The income report |
| `/second-opinion:risk-analysis` | The risk and stress-test report |
| `/second-opinion:fixed-income` | Today's rate environment against history |
| `/second-opinion:retirement` | The "am I on track" projection, asking only for what it is missing |
| `/second-opinion:tax-aware` | This year's tax position |
| `/second-opinion:trade-review` | The review of your past trades |
| `/second-opinion:trade-journal` | Your journal, and whether you are following your plans |
| `/second-opinion:spending` | The latest month's spending review |

`valuation`, `options`, `trading`, `fundamental-research`, `real-estate` and `statement-import` need something to work on, so on their own they ask one question first, such as which ticker. `get-started` runs the first-run setup, or, once you have a profile, offers to revisit it with your current answers shown.

## What leaves your machine

Keys sit in a `.env` you own and records are JSON files on your disk. These things do go out:

- **Data requests** to SnapTrade or E*Trade for your accounts, and to Yahoo Finance, SEC EDGAR, and FRED for market data.
- **Web searches** during deep research, run through Claude Code's own tools. Holding values, income, account names, and your name stay out of them.
- **The conversation with the model**, including the script results Claude reads. That is Anthropic's model by default, or an [open model through Ollama](docs/ollama.md), which can keep it local.
- **Report pages.** By default they are served from your own Mac and stay there; live pages poll quotes from E*Trade or Yahoo for the symbols on the page. A question asked in a page's chat bar goes to the model through your own Claude Code, like any other message. Chats are saved on your Mac in the plugin's data directory (the newest 50 a page); delete any of them under Past chats. With `pages.mode` set to `static`, and for deep results whose link is saved, pages are published as private Artifacts on your claude.ai account. Ask for the answer in chat if you do not want a page at all.

## Safety and disclaimer

**Orders need your approval twice.**

1. Claude shows a preview of the order in chat and places nothing until you say yes in your own message. A yes covers only the orders in that preview.
2. A hook (`hooks/gate.sh`) then makes Claude Code ask you to approve the command itself. This applies to every order, cancellation, and brokerage disconnect, even when Claude Code would otherwise run commands without asking. In bypass-permissions mode those commands are blocked outright.

Read-only connections cannot trade, and if an order fails, the rest of the batch is not placed.

**Disclaimer.** This is an open-source personal project released under the [MIT License](LICENSE): provided as-is, with no warranty of any kind and no guarantee that it works correctly, completely, or at all. Nothing here is financial, investment, tax, or legal advice. By using it you accept that:

- **Orders are real.** With a trade-enabled connection, a confirmed order goes live to your brokerage. The only practice environments are SnapTrade's read-only `SANDBOX` brokerage and E*Trade's sandbox (`ETRADE_SANDBOX=1`), which use fake accounts.
- **The AI can be wrong.** A language model can misread a request, mix up a ticker, quantity, or side, misinterpret a preview, or act on stale or delayed data. The safeguards reduce this risk; they do not remove it. Read every preview yourself before approving.
- **Bugs happen.** This code, the SnapTrade SDK and service, E*Trade's API, Yahoo Finance data, and your brokerage can each fail or return wrong data, and those failures can cost money.
- **You are responsible.** The author and contributors accept no liability for any loss, damage, missed trade, unintended trade, tax consequence, account restriction, or anything else arising from use of this software, whether caused by the code, the model, the data, or the services it depends on.
- **Third-party terms apply.** Your use of SnapTrade, E*Trade, Yahoo Finance, SEC EDGAR, FRED, and your brokerage is governed by their terms, not this project's.

Sensible precautions: connect accounts read-only unless you need to trade, start with small orders, and check your brokerage's own order history after any trade. To report a security issue, see [SECURITY.md](SECURITY.md).

## Documentation

- [Installing](docs/install.md): marketplace, checkout, scripted, and manual installs
- [Connecting brokerages](docs/connecting-brokerages.md): SnapTrade, E*Trade, read-only and margin accounts
- [Configuration](docs/configuration.md): settings and environment variables
- [Example questions](docs/examples.md): what to ask each skill
- [Deep research](docs/deep-research.md): deep valuation, the deep picker, their re-checks, and the reviews that run on request
- [Running on open models with Ollama](docs/ollama.md)
- [Running the scripts yourself](docs/running-scripts.md) and the [script reference](docs/scripts.md)
- [How skills are written](docs/skill-style.md)
- [Troubleshooting](docs/troubleshooting.md)

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: create a virtualenv, `pip install -r requirements-dev.txt`, and run `python -m pytest tests -q`.

## License

MIT. See [LICENSE](LICENSE).

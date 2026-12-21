---
name: valuation
description: Estimates fair value and the return at today's price with DCF, multiples, dividend discount, Graham/Buffett checks, or a deep dive that researches filings and values scenarios by segment. Use when asked what something is worth, a fair price or a deep dive.
---
Estimates what a security is worth from its fundamentals, and what buying at today's price would earn a year.

Quick mode runs a discounted-cash-flow range cross-checked against comparable multiples, dividend discounting and Graham/Buffett arithmetic. Deep mode sends research subagents through the filings and news, keeps a sourced ledger of the beliefs the value rests on, and values named scenarios segment by segment. It has no access to brokerage accounts.

## Background

### Where the numbers come from

- `fundamentals.py`, `inputs.py` and `peers.py` read Yahoo. `intrinsic-inputs.py` reads SEC EDGAR, and FRED's keyless CSV endpoint for two yields.
- `dcf.py`, `ddm.py`, `comps.py` and `intrinsic.py` are pure math on a JSON input. Each script's docstring is its input and output contract.
- `intrinsic-inputs.py` needs the fundamental-research skill installed and `EDGAR_USER_AGENT` set. Exit 4 `SKILL_MISSING` says so when it is not.
- Web search is only for what the scripts do not return: analyst estimates and qualitative context.

### What `inputs.py` builds

`inputs.py <symbol> [--erp RATE --erp-date YYYY-MM-DD]` emits a filled `dcf.py` input, three scenario inputs and a filled `ddm.py` input, with nulls where the data cannot fill a field. Every derived value is echoed with its source in `assumptions`.

| Field | How it is built |
|---|---|
| `fcf0` | Free cash flow **to the firm**: the annual statement's free cash flow plus after-tax interest, so it matches the WACC and the net-debt subtraction. When the latest year is above the average margin over the statements, the average is used and the source says so. |
| `wacc` | A weighted cost of capital: CAPM cost of equity on the 10-year Treasury (^TNX) with beta pulled a third of the way toward 1, cost of debt from interest expense over total debt, market-value weights on debt net of cash (a company holding more cash than debt carries no debt weight, matching the net-debt subtraction in `dcf.py`; gross debt when cash is unknown), debt after tax, and never below the Treasury plus 2.5 points. The equity risk premium is a dated default (4.41%, Damodaran implied, 2026-11-01) flagged `ERP_DEFAULT`, and `ERP_STALE` after 180 days; `--erp RATE --erp-date YYYY-MM-DD` replaces it with a dated figure between 2% and 10%. |
| `growth_rate` | The lower of the revenue and free-cash-flow CAGRs, kept within 0–15%. |
| `dcf_scenarios` | `bear`, `base` and `bull` inputs that differ in the business assumption, not the discount rate. Each fades growth in a straight line to terminal growth, from below, at, and above the hint. |
| `business_type` | From Yahoo's sector. |
| `flags` | For a bank or insurer, a REIT, or a regulated utility, a `DCF_NOT_MEANINGFUL_FOR_…` flag says the cash-flow DCF says little and names what to use. `NEGATIVE_FCF` says the same for any company burning cash. |
| `shares_outstanding` (in `assumptions`) | Yahoo's implied count across every share class when present, else `sharesOutstanding`, else the statement figure. `SHARE_CLASSES_COMBINED` fires when the implied count is more than 5% above the one-class figure. |
| `assumptions.nci_share`, `LARGE_MINORITY_INTEREST` | The share of net income that goes to noncontrolling interests. At 10% or more the flag fires, `fcf0` is scaled to the parent's share, and the tax rate excludes the partners' earnings. Book value understates the claim, so a deep model values it from the minority's earnings. |
| `CORPORATE_ACTION_SUSPECTED` | Today's share count is under 0.75 or over 1.33 times the latest statement's diluted average shares, or Yahoo's split record shows an adjustment after the latest annual statement (spin-offs appear as fractional ratios; Yahoo restates share history, which hides them from the ratio). The statements may describe a business or share count that no longer exists. Per-share values are not meaningful until a post-action year is reported. |
| `CURRENCY_MISMATCH` | The statements are in another currency than the share price (a foreign filer, such as an ADR). `fcf0`, net debt and every per-share value built from them are in the statements' currency, so a DCF value cannot be set against the price or give a return. |
| `assumptions.fcf0_latest`, `dcf_input_latest`, `CYCLICAL`, `CYCLE_BASE_SPLIT` | `CYCLICAL` fires when the cash-flow margin swings widely across the statements. `dcf_input_latest` then reruns the DCF on the latest year's cash flow. `CYCLE_BASE_SPLIT` fires when the two bases differ more than 2x: present both values, never one base. `intrinsic.py`'s `normalized` block gives a mid-cycle view. |
| `ddm_input` | Discounts at the cost of equity. `dividend_cagr` runs over complete calendar years. |

- The three `dcf_scenarios` results are the range to present. The sensitivity grid inside each result is the discount-rate range.

### What `dcf.py` and `ddm.py` add

- **Reverse DCF.** With `current_share_price` in the `dcf.py` input, the output's `implied` block gives the stage-1 growth and the terminal growth that each reproduce the price. A value is null when no admissible rate does.
- **Per-year growth.** `stage1_growth` takes per-year rates for an explicit high-growth phase tapering to stable growth.
- **`ddm.py`** runs Gordon, two-stage, and H-model dividend discounting from one JSON input.

### What `peers.py` and `comps.py` do

- `peers.py` emits only the multiples that fit the target's kind of business, and echoes `business_type` and `metrics_used`:

  | Kind of business | Multiples |
  |---|---|
  | Bank or insurer | P/E and P/B |
  | REIT | Price to funds from operations and EV/EBITDA |
  | Utility | P/E, P/B and EV/EBITDA |
  | Everything else | All six |

- `comps.py` leaves implied values that are not positive out of its summary and names them in `excluded_from_summary`.

### What `intrinsic-inputs.py` builds

- Ten fiscal years of the fundamentals annual table from SEC EDGAR, the current price, and the Moody's Aaa and 10-year Treasury yields from FRED (AAA and DGS10).
- A `business_type` set from the SEC SIC code in the EDGAR submissions index:

  | SIC | `business_type` |
  |---|---|
  | Banks, brokers and insurers | `financial` |
  | 6798 | `reit` |
  | 6798 with no revenue line, or interest more than half its revenue (a mortgage REIT) | `financial` |
  | 4910-4941 | `utility` |
  | Anything else | `industrial` |

- `--business-type` overrides the SIC reading. The `sic` and the reason are echoed in `assumptions`.
- The output's `intrinsic_input` is what goes into `intrinsic.py`.

### What `intrinsic.py` computes

- The Graham number, Graham's growth formula, net current asset value and the net-net test, and the seven-point defensive-investor checklist.
- Owner earnings with an explicit maintenance-capex estimate, and seven quantifiable Buffett tenets.
- A `normalized` block: ten-year average owner earnings and EPS, a Graham number on the ten-year EPS, and a mid-cycle `dcf_input_mid_cycle`.
- A margin-of-safety row per estimate.
- `intrinsic.py` does not discount. `dcf.py` on `buffett.dcf_input` gives the ten-year owner-earnings present value, and `dcf.py` on `normalized.dcf_input_mid_cycle` gives the mid-cycle case.
- **Averaging.** Owner earnings are averaged per share, each year on its own share count, so a company that issued shares to grow is not marked down for having been smaller.
- **`CYCLE_PEAK`** fires when the latest owner earnings run 1.5x the average.
- **`OWNER_EARNINGS_MOSTLY_NEGATIVE`** fires when owner earnings were not positive in half or more of the years. The mid-cycle input is then withheld.
- **Default growth rate.** The smaller of the EPS CAGR and revenue growth over the table, clipped to 0-8%. Revenue growth is the lower of the total and the per-share rate, so neither share issuance nor buybacks are credited.
- `inputs.growth_rate.source` spells out the arithmetic. `inputs.growth_alternatives` gives both CAGRs and the growth-formula value at 5%, 10% and 15%, so the sensitivity is visible without a rerun.
- **Overrides.** Pass `growth_rate`, `maintenance_capex`, `business_type`, or `discount_rate_floor` in the input to rerun with other values.

### How `intrinsic.py` treats each business type

| `business_type` | What changes | The yardstick it gives |
|---|---|---|
| `financial` | The current ratio, NCAV and net-net are null (`NOT_APPLICABLE`). The financial-condition test is equity / total assets >= 8%. The little-debt tenet is skipped. The DCF handoff is flagged `DCF_NOT_MEANINGFUL_FOR_FINANCIALS` with net debt zeroed. | `buffett.book_value_tests`: P/B against latest and ten-year ROE. |
| `reit` | Maintenance capex defaults to 1% of revenue. Gains on property sales are taken out of owner earnings. Growth runs on the AFFO proxy per share. The Graham number and growth formula carry `GAAP_EPS_UNDERSTATES_REIT` and are left out of the margin of safety. | `buffett.reit_tests`: the AFFO proxy per share with its growth, price / AFFO proxy, dividend yield and growth, payout, net debt / EBITDA and a `ddm_input`. |
| `utility` | Maintenance capex is depreciation (spending above it grows the rate base). The DCF handoff is flagged `DCF_NOT_MEANINGFUL_FOR_UTILITIES`. | `buffett.utility_tests`: P/E, P/B, ROE latest and ten-year, dividend yield, payout, dividend growth and a `ddm_input` to run through `ddm.py`. |

- The REIT AFFO proxy is net income plus all depreciation less a 1% reserve. A company's own reported AFFO will differ.
- Other one-off gains (a stake sold, a revaluation) stay in the proxy, so read `CYCLE_PEAK` on a REIT as "check for a gain".

### What `render.py` takes and shows

- It turns the collected results into one self-contained HTML page for the Artifact tool (light and dark themes; no external scripts).
- There is no single combined script, so its input is an object you assemble:

  | Key | Value |
  |---|---|
  | `symbol` | The ticker |
  | `price` | The current share price |
  | `dcf` | The `dcf.py` result |
  | `dcf_owner_earnings` | The `dcf.py` result on `buffett.dcf_input` |
  | `dcf_mid_cycle` | The `dcf.py` result on `normalized.dcf_input_mid_cycle` |
  | `intrinsic` | The `intrinsic.py` result |
  | `comps` | The `comps.py` result |
  | `ddm` | The `ddm.py` result |
| `returns` | The `returns.py` result in `convergence` mode, shown as one tile of bear / base / bull annualized returns |

- Every key is optional, with at least one of `dcf`, `intrinsic`, `comps`, `ddm` present. A bare `dcf.py` or `intrinsic.py` result is wrapped.
- The page shows stat tiles: price, DCF fair value, Graham number, growth-formula value, mid-cycle and owner-earnings DCF, comps median, DDM value.
- It shows each method's margin of safety as bars, and the WACC × terminal-growth grid as a heatmap coloured around the current price with the base case outlined.
- It shows the Graham checklist and Buffett tenets as pass/fail lists, owner earnings by year, the normalized block, the comps and DDM tables and the flags.
- It prints `{"out", "title", "symbol", "methods", "flags"}`.
- The only figure it derives is the discount to price for the DCF, comps and DDM values (1 − price / value), stated in its note.

### Depth

The saved depth decides the default; when it is deep, the session's depth rule says what changes. In standard depth:

- Quick answers "what's X worth", "value check", "fair price", several tickers and the screener funnel's price check.
- These words upgrade one request to Deep: "deep dive", "in depth", "full valuation", "dig into X", "what could go wrong with X's plan".
- A single ticker with no such words gets Quick, ending with one line: a deep version is available, and it sends roughly eight to eleven research subagents and spends about 25 web searches.

### What `returns.py` adds

- The annualized return (IRR) from buying at today's price and holding to the horizon (5 years by default), with the total multiple and the exit value that would earn the hurdle (10% by default).
- `convergence` mode (quick): the price closes on a fair value by the horizon. Buying at fair value earns exactly the cost of equity.
- `paths` mode (deep): `model.py`'s `returns_input`, with its yearly distributions and exit value.
- `TOTAL_LOSS` fires when nothing comes back to the holder.

### What `model.py` does (deep mode)

- It values a company as a sum of segments under named scenarios. Its docstring is the full contract.
- Segment kinds:

  | `kind` | Use for |
  |---|---|
  | `operating` | A business line: revenue growth, EBIT margin and sales-to-capital by year, its own discount rate, and a Gordon or exit-multiple terminal value |
  | `cost` | Unallocated corporate cost, valued as a negative perpetuity |
  | `asset` | A stake, land or other item at a stated value |
  | `venture` | A long shot: probability × value if it works, less its cost |
  | `residual_income` | A bank or insurer: book value plus the present value of returns above the cost of equity |

- `discount_premium` with `premium_reason` raises one segment's discount rate for a doubtful or vague plan. `value_ex_premiums` shows the value without any premium.
- A scenario overrides named segment fields. `fails` ends a segment at a year with a salvage value.
- `"stress": true` marks the one compound stress test (several risks landing at once). It is valued like any scenario, the page labels it "Stress test", and the deep picker's gate reports it without judging it. Never the first scenario, and at most one.
- Each scenario's `path` and `exit` feed `returns_input`.
- `implied` is what today's price implies: the one shift to every operating margin (or to every residual-income ROE) that makes the first scenario worth the price.
- Flags: `TERMINAL_HEAVY`, `NEGATIVE_EQUITY`, `MARGIN_ABOVE_HISTORY`, `REINVESTMENT_NEGATIVE`.

### The deep-mode case folder

Each deep run keeps its work in `DIR/deep-SYMBOL/`, where DIR is the session scratchpad. `deep_prep.py` makes the folder and everything marked "prep" below.

| Path | Holds |
|---|---|
| `baseline/INDEX.md` | Prep. The research pack's index: every file with its size, the headline figures, what is missing and why, and the script commands resolved to absolute paths. Subagents start here. |
| `baseline/*.json` | Prep. `edgar.json`, `fundamentals.json`, `inputs.json`, `intrinsic-inputs.json`, `intrinsic.json`, `quick_value.json`, `sentiment.json` (news, short-sale volume and the `analysts` consensus), `earnings.json`, `redflags.json`, `forensic-checks.json`, `pack.json` |
| `baseline/releases/<filing date>.txt` | Prep. The text of the latest twelve earnings releases |
| `baseline/filings/` | Prep. The latest 10-K as `10k-item1.txt`, `10k-item1a.txt`, `10k-item7.txt`, `10k-item8.txt`, `10k-item9a.txt`, with `10k-item1a-diff.txt`, `10k-item8-diff.txt`, `10k-items.json`, `segment-note.txt`, and the latest 10-Q's `10q-item1.txt` (the financial statements and notes, with the latest quarter-end balance sheet) and `10q-item2.txt`. When the 10-K's Items are stubs that only point to another page, the text is in `10k-full.txt` and the stub files are listed in `missing`. |
| `baseline/picker-industry-*` | Prep. Copies of the `--industry` files, when the deep picker passed any |
| `budget.json` | Prep. The web-search budget. Only `budget.py` writes it. |
| `model.skeleton.json` | Prep. A `model.py` input with `price`, `shares_outstanding`, `base_discount_rate`, `tax_rate`, `cost_of_debt`, `annual_dilution` and the defaults filled, empty `claims`, `segments` and `scenarios`, and `_notes` giving each value's source and what is left to fill |
| `research/<role>.md` | One findings file per research role |
| `ledger.json` | The belief ledger: `id`, `belief`, `holder`, `stakes`, `verdict`, `if_true` (`up` or `down`), `headline`, `takeaway`, optional `effect_per_share`, `for` and `against` (each `claim`, `source`, `date`), `consequence`, `thread` |
| `threads/<n>-<slug>.md` | One file per deep-dive |
| `model.json` | The `model.py` input: the filled skeleton. `_notes` stays in it; `deep_run.py` drops top-level keys that start with `_`. |
| `model.out.json`, `returns.out.json`, `runs.json` | Written by `deep_run.py`: the `model.py` output, the `returns.py` output, and one entry per run |
| `custom/*.py` | Calculations the engine cannot express, each printing JSON |
| `blocks.json` | The page's blocks and the company summary: `{"blocks": [...], "company": {"summary"}, "as_of"?, "notes"?, "missing_roles"?}` |
| `page.json`, `page.html` | Written by `render_deep.py --case` from `model.out.json`, `returns.out.json`, `ledger.json`, `blocks.json` and `baseline/fundamentals.json` |

- A pack source that fails is named in `missing` with the reason under Missing in `INDEX.md`, and the run goes on.
- The pack's `summary.flags` carries `CURRENCY_MISMATCH` and `THIN_EDGAR_HISTORY` when they fired. Each message is in `summary.flag_notes` and at the top of `INDEX.md`.
- With `CURRENCY_MISMATCH`, `quick_value.json` has a null `basis` and no bear, base, bull or return.
- `THIN_EDGAR_HISTORY` means `edgar.json` has no annual rows or no 10-K was found: a foreign filer, or a successor registrant whose filings sit under a predecessor. The pack's figures then come from Yahoo alone.
- Money and share counts in the model are in millions. The pack's JSON files are in absolute currency.
- `budget.py` plans: `valuation` holds 25 searches (`forensic` 1, `claims` 3, `industry` 6, `segments` 1, `threads` 8, `threads_round2` 4, `red_team` 2). `valuation-picker` is the same with `industry` 4, so 23.
- Every `budget.py` command prints `caps`, `used`, `used_total`, `remaining`, `threads_allowed`, `round2_threads_allowed` and `flags` (`ROLE_OVER_CAP`, `OVER_BUDGET`).
- `threads_allowed` is the lowest of 4, half of what is left of the `threads` cap, and half of `remaining`. `round2_threads_allowed` is the same for the `threads_round2` cap, with 2 in place of 4. So a thread round never spends the searches kept for the next round or the red team.
- `deep_run.py` prints each scenario's `value_per_share`, `value_ex_premiums`, `upside`, `irr` and `change_vs_prev` (against the same-named scenario in the run named by `compared_to`; null on the first run), plus `implied` and the flags of `model.py` and `returns.py`.
- Its `compared_to` is the previous run's number, or the `run` number passed as `--compare-to N`.
- Its `max_move` is the largest absolute `change_vs_prev`, and `round2_due` is true when that is above 10%.
- Its `unmatched` lists each scenario with no same-named scenario in the other run (`name`, `run`, `value_per_share`), and any entry raises `SCENARIOS_CHANGED`.
- Its `position` says where the price sits among the scenario values: `brackets_price`, `all_above_price` (every value is above the price) or `all_below_price`.

`render_deep.py` opens with an About card, then the scenario table and the price against the scenarios.

- The About card shows the company name, profile facts and a business summary, then a five-year weekly share-price chart. The facts come from `baseline/fundamentals.json`, and the summary is the one you write in `blocks.json`; without one the card shows Yahoo's business description.
- A failed chart fetch leaves the chart out and adds `PRICE_HISTORY_UNAVAILABLE` to the flags.
- After the scenarios, the page shows the blocks you list, in your order. `segments`, `drivers`, `ledger`, `track_record`, `forensics`, `skepticism`, `sensitivity`, `custom` and `text` are described in its docstring.
- A ledger claim without a source and a date is exit 2.

### Reference files

Read these with the Read tool and ground the answer in what they say. Do not answer these topics from memory, even if you recognise the underlying papers.

- Read `references/dcf-methods.md` before answering a question that involves any of these:
  - cash-flow measures (FCFF, FCFE, NOPAT), or which discount rate matches which cash flow
  - terminal-value mechanics, or why small WACC/g changes swing value
  - EVA / economic profit / MVA, or reconciling EVA with FCF
  - dividend discount models (Gordon, multi-stage, stochastic, Markov)
  - startup / pre-profit valuation and the systematic DCF biases against high-growth firms
  - deriving WACC inputs (beta, equity risk premium, after-tax cost of debt) from first principles
  - comparable-multiples methodology (which multiples, peer selection, transaction comps) or Adjusted Present Value (APV)
- Read `references/value-investing.md` before answering anything about Benjamin Graham, Warren Buffett, value investing, the margin of safety, the Graham number, net-nets or net current asset value, owner earnings, or a "value screen".
- `references/value-investing.md` maps every figure `intrinsic.py` emits to its source (Graham's chapters 11, 14, 15 and 20; the 1977, 1983, 1986 and 1992 Berkshire letters; Greenwald).
- `references/deep-roles.md` holds the brief for each deep-mode research subagent. A subagent reads the Shared rules section and its own role section from the file itself.

## Scripts

Run with the Bash tool. All print JSON on stdout.

```bash
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/fundamentals.py" <symbol> [--quarterly]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/inputs.py" <symbol> [--erp RATE --erp-date YYYY-MM-DD]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/peers.py" <symbol> --peers A,B,C
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/dcf.py"   <<< '<input json>'
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/ddm.py"   <<< '<input json>'
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/comps.py" <<< '<input json>'
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/intrinsic-inputs.py" <symbol> [--years 10] [--business-type industrial|financial|reit|utility]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/intrinsic.py" <<< '<input json>'
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/render.py" --in valuation.json --out page.html
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/returns.py" <<< '<input json>'
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/deep_prep.py" SYMBOL --case DIR/deep-SYMBOL [--plan valuation|valuation-picker] [--industry FILE ...]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/budget.py" DIR/deep-SYMBOL add ROLE=N [ROLE=N ...]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/budget.py" DIR/deep-SYMBOL
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/deep_run.py" --case DIR/deep-SYMBOL [--label TEXT] [--compare-to N]
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/valuation/scripts/render_deep.py" --case DIR/deep-SYMBOL
"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/stock-screener/scripts/picks.py" save-deep SYMBOL --case DIR/deep-SYMBOL [--source URL]
```

| Script | What it does |
|---|---|
| `fundamentals.py` | Company profile plus financial statements from Yahoo. `--quarterly` adds quarterly statements. |
| `inputs.py` | Filled `dcf.py` and `ddm.py` inputs, with `dcf_scenarios`, `assumptions`, `business_type` and `flags`. |
| `peers.py` | The `comps.py` input: target and peer multiples from Yahoo. |
| `dcf.py` | Two-stage DCF with a WACC × terminal-growth sensitivity grid and, given `current_share_price`, the `implied` block. |
| `ddm.py` | Gordon, two-stage and H-model dividend discounting. |
| `comps.py` | Peer-median multiples and the value each implies for the target. |
| `intrinsic-inputs.py` | Filled `intrinsic.py` input: EDGAR annual table, price, FRED AAA and DGS10 yields, business type from the SIC code. |
| `intrinsic.py` | Graham and Buffett figures, checklists, the `normalized` block and margin-of-safety rows. |
| `render.py` | The interactive page from the collected results. |
| `returns.py` | Annualized return at today's price per scenario, in `convergence` or `paths` mode. |
| `deep_prep.py` | Everything a deep valuation needs before research starts: the case folder, the research pack in `baseline/`, `budget.json` and `model.skeleton.json`. Prints `summary`, `missing`, `budget`, `index`, `skeleton` and `flags`. |
| `budget.py` | The search budget in `budget.json`. `add` records the searches each role used in a round. With only the folder it prints the status. |
| `model.py` | Segment-by-segment, scenario-by-scenario valuation with the path to the horizon and `returns_input`. `deep_run.py` runs it. |
| `deep_run.py` | One pass of the arithmetic: `model.py` on `model.json`, then `returns.py` on its `returns_input`. Writes `model.out.json`, `returns.out.json` and `runs.json`, and prints the scenarios with `max_move`, `round2_due` and `position`. |
| `render_deep.py` | The deep-mode page: an About card with the company profile, business summary and five-year weekly share-price chart, the scenario table, the price strip, then the chosen blocks. `--case` assembles `page.json` from the case folder and `baseline/fundamentals.json`, fetches the price history, and writes `page.html` beside it. |
| `picks.py save-deep` | The stock-screener skill's pick store: keeps the deep valuation as the baseline its re-checks measure against. |

| Exit code | Meaning | What to show |
|---|---|---|
| 2 | Bad input. For `render.py`, no script result is present. For `render_deep.py`, a missing `model.out.json` or `blocks.json`, an unknown block, an undated ledger claim, a company summary over 80 words or with an advice word, or a malformed price history. For `deep_prep.py`, a ticker the SEC does not list or an `--industry` file that does not exist. For `deep_run.py`, no `model.json`, a `--compare-to` run that `runs.json` does not have, or a model that `model.py` or `returns.py` rejects; nothing is written. For `budget.py`, an unknown role or no `budget.json`. | `error` |
| 4 | `intrinsic-inputs.py` and `deep_prep.py`. `SKILL_MISSING`: the fundamental-research skill is not installed. `CONFIG_MISSING`: a script reported that EDGAR is not configured. | `error` |
| 5 | A data source (Yahoo, EDGAR) returned an error. For `deep_prep.py`, `EDGAR_UNREADABLE`: the SEC refused the requests or is down, so the pack has no `edgar.json`. | `error` |
| 6 | Python dependencies missing | `error`, and say the get-started skill repairs it |

## Steps

A call with no ticker (the skill invoked on its own) asks one question, which company, and runs nothing until it is answered.

**Quick (standard depth; one company or several)**

1. Identify the security. Run `fundamentals.py <symbol>` for current market data (price, market cap, shares outstanding) and the statements: at minimum 3-5 years of income statements, balance sheets and cash flow statements.
2. Run `inputs.py <symbol>`. Read `business_type` and `flags`.
3. Pick the methods from this table. More than one row can apply.

   | Kind of company | What to do |
   |---|---|
   | Banks, insurers, brokers and mortgage REITs | No cash-flow DCF. Lead with `intrinsic.py`'s `book_value_tests` (price to book against return on equity), then P/E and P/B against peers. |
   | Property REITs | No cash-flow DCF and no Graham number against the price. Lead with `reit_tests` (price to the AFFO proxy, its per-share growth, dividend yield, payout, net debt / EBITDA), run `ddm.py` on its `ddm_input`, and cross-check with `peers.py` (price to funds from operations). |
   | Regulated utilities | No cash-flow DCF. Lead with `utility_tests`, run `ddm.py` on its `ddm_input`, and cross-check P/E and P/B against other utilities. |
   | Mature, dividend-paying companies | Supplement the DCF with `ddm.py`. |
   | High-growth companies | Use a multi-stage DCF with an explicit high-growth phase tapering to stable growth (`stage1_growth` per-year rates, or the `ddm.py` H-model for dividends). |
   | Established, profitable companies, or any question framed in Graham or Buffett terms | Run `intrinsic.py` alongside the DCF for the Graham number, the growth formula, net current asset value, owner earnings, and both checklists. Hand its `buffett.dcf_input` to `dcf.py` for the owner-earnings present value. |
   | Companies with changing capital structure | Consider Adjusted Present Value (APV) instead of the standard WACC-based DCF. |
   | Early-stage / pre-profit companies | Flag the systematic DCF biases against high-growth, long-payback firms identified in the literature. Widen the valuation range accordingly. |

4. If a `DCF_NOT_MEANINGFUL_FOR_…` flag, `NEGATIVE_FCF` or `CURRENCY_MISMATCH` fired, do not present the DCF as an estimate of value. Skip to step 9.
   - With `CURRENCY_MISMATCH`, say that no cash-flow value is given because the statements are in another currency, and value the company on multiples in the price currency.
5. Review the historical record in the statements: revenue growth, operating margins, NOPAT, capex, D&A, changes in working capital, and free cash flow (FCFF).
6. Challenge each entry in `assumptions` against that record instead of accepting it, and state the ones you keep.
   - `wacc`: CAPM for the cost of equity and the company's effective borrowing cost for the cost of debt.
   - Growth: a 5-10 year scenario period based on historical trends, adjusted for known catalysts or headwinds.
   - Terminal growth: a conservative perpetual rate, typically 2-3%, never exceeding long-term nominal GDP growth.
7. Run `dcf.py` on all three `dcf_scenarios` inputs (`bear`, `base`, `bull`). Keep `current_share_price` in each input to get the `implied` block.
   - `dcf.py` discounts the projected cash flows and the terminal value to enterprise value, subtracts net debt for equity value, and divides by shares for per-share fair value.
   - The three results are the range. The sensitivity grid inside each result shows how WACC and perpetual growth move it.
   - Run `returns.py` in `convergence` mode on the three results: `fair_value` from each `fair_value_per_share`, `cost_of_equity` from `inputs.py`'s `assumptions.cost_of_equity.value`, `dividend_yield` from `inputs.py`'s `ddm_input.dividend0` / price (0 when null). If `cost_of_equity` is null, use `inputs.py`'s `wacc` and say so.
8. Note the terminal-value share of total value in each result.
9. Cross-check against trading comparables (EV/EBITDA, P/E, EV/Sales). Choose peers in the same line of business, run `peers.py <symbol> --peers A,B,C`, and pipe its output into `comps.py`. Say which peers you chose.
10. If step 3 calls for `intrinsic.py`:
    1. Run `intrinsic-inputs.py <symbol>`.
    2. Challenge the growth rate, the maintenance-capex method, the business type, and the discount-rate floor before presenting.
    3. Pipe `intrinsic_input` into `intrinsic.py`, with your own `growth_rate`, `maintenance_capex`, `business_type` or `discount_rate_floor` when you changed one.
    4. Run `dcf.py` on its `buffett.dcf_input`, and on `normalized.dcf_input_mid_cycle` for the mid-cycle case.
11. If step 3 calls for `ddm.py`, run it on the `ddm_input` from `inputs.py`, `reit_tests` or `utility_tests`.
12. Compare with other analysts' estimates and ratings from a web search. Do this only after your own work is complete; do not reference other analysts before then.
13. Deliver the page.
    1. Write the results you ran, including `returns`, to one file, `DIR/valuation.json`: the `render.py` input object from Background. DIR is the session scratchpad.
    2. Run `render.py --in DIR/valuation.json --out DIR/valuation.html`.
    3. Show the page by the "Show the page" rule as `valuation-SYMBOL`, live `SYMBOL`; on `static`, publish the HTML with the Artifact tool: icon chart, description "Valuation: SYMBOL at PRICE". Republish the same file path on later runs so the link stays stable.
    4. Reply with the published-page format below.
14. If the Artifact tool is not available in the session, follow the "No Artifact tool" rule: save the page with `local_page.py` and reply with the page format. The markdown fallback is the last resort.
15. With several companies, skip the page and reply with one row each: price, bear / base / bull value, and the base-case annualized return.

**Deep (one company)**

1. Run `deep_prep.py SYMBOL --case DIR/deep-SYMBOL`. Read `summary`, `missing`, `budget` and `flags` from what it prints, not from the files.
   - When the deep picker runs this valuation, add `--plan valuation-picker` and one `--industry FILE` for each industry object and notes file it handed over.
   - If it exits 4, stop. Say deep mode needs SEC EDGAR; in standard depth offer quick mode, and in deep depth say no fair value can be given without it.
   - An EDGAR contact that is not set does not exit 4. `flags` then carries `DEFAULT_USER_AGENT`: the SEC may refuse the requests. Say so once and that the get-started skill sets it.
   - If it exits 5, the SEC could not be read and there is no pack. Stop the same way as for exit 4, and dispatch no research role. If the `error` names `DEFAULT_USER_AGENT`, say that the get-started skill sets the EDGAR contact and that the run can be retried after it.
   - Otherwise go on with what `missing` names, and list in the reply's Flags the files a role needed.
   - `BUDGET_KEPT` means the case folder already had a budget from an earlier run, and its count carries on.
   - If `flags` carries `CURRENCY_MISMATCH`, carry it into step 6: build the model in one currency, converting with a dated exchange rate recorded as a ledger entry. Name the flag in the reply's Flags.
   - If `flags` carries `THIN_EDGAR_HISTORY`, tell each research role that the pack lacks the annual table and the 10-K text, and that filings come through `filing.py --url` from the filing index or the predecessor registrant. Name the flag in the reply's Flags.
   - A dotted ticker (`BRK.B`) is prepared in the dash form (`BRK-B`), printed as `symbol`. Use that form in the later commands.
2. Tell the person deep mode has started and roughly how many research tasks it will run.
   - The session has one shared pool of about 200 searches, and `budget.json` is this run's share of it.
   - For several companies, run two or three deep valuations at a time. Each dispatches up to five subagents at once, and the session caps both concurrent subagents and web searches. Count 25 searches per company and keep 20 in reserve.
3. Dispatch the four round-1 roles in one message with the Agent tool (general-purpose type): Forensic accountant, Management claims, Industry and news, Segment economics.
   - Keep each prompt to these items: the absolute path of `references/deep-roles.md` with the two sections to read (Shared rules and the role's own), the case folder path, the symbol, today's date, and the role's search cap as a hard limit.
   - End each prompt with the instruction to start from `baseline/INDEX.md` in the case folder. The index holds the pack's files and the resolved script commands, so the prompt lists neither.
   - The caps are in `budget`'s `caps`: `forensic`, `claims`, `industry`, `segments`.
   - If the Agent tool is unavailable, run the roles one after another yourself, and say so in the reply.
4. Run `budget.py DIR/deep-SYMBOL add forensic=N claims=N industry=N segments=N` once, with the searches each role reported.
   - The roles never record their own (deep-roles.md says so). Do not pass `budget.py` commands into their prompts. If a role failed or wrote no file, add its name to `missing_roles` and go on.
5. Merge the candidate beliefs into `ledger.json`. Combine duplicates. Set `verdict` to `open` where the evidence is thin. Rank by stakes, then by how evenly the evidence splits.
   - Stakes are how much value moves if the belief is wrong, never how much attention the belief gets in the news.
   - A belief settled by a single source, or by a policy that can be reversed, keeps its stakes and stays eligible for a thread.
   - Give every entry `if_true`: `up` when the belief, if true, raises the value, `down` when it lowers it. The page combines it with the verdict to mark each row as working for or against the value.
   - Give every entry a `headline`, a label of a few words such as "Questionable SMB growth" (at most 60 characters), and a `takeaway`: one plain sentence saying what the research concluded. Update both after each thread. Add `effect_per_share` when a model rerun measured what the belief's consequence did to the central value.
6. Copy `model.skeleton.json` to `model.json`, read its `_notes`, and fill it. Leave `_notes` in the file.
   1. Take the segments from `research/segments.md`, plus a `cost` segment for unallocated corporate cost when it is reported.
   2. Anchor each driver on the segment's history. Move it only where a ledger entry gives a dated reason.
   3. In a year when revenue shrinks, set that year's `sales_to_capital` to about 4 unless the history shows inventory being released. At the normal ratio, a shrinking year hands back far more capital than builders and manufacturers actually free up.
   4. Write three to five scenarios that differ in their story (what happens to the business), not just in a growth shift. Each has a `summary` and its `must_be_true` list. Set `"central"` to the central scenario's name: the model keeps it first, and without it the model is legacy and the picker will not gate it.
      - The worst of them is the severest single story: the one risk that hurts most lands hard, at the worst dated evidence supports, while the rest of the business runs as in the central case. Size it from the company's own record (its worst past downturn) or the industry's, not by stacking risks. Do not soften it to make a return look better. It names that one risk in `"risk_ids"`.
      - When two or more risks could plausibly land together, add one more scenario that stacks them, with `"stress": true` and `"risk_ids"` naming the two or more distinct risks. It is the stress test: shown on the page, not judged by the deep picker's gate, and the gate honours the label only when those risks are named. It may be a sixth scenario.
      - Include at least one scenario better than the central one (a higher `value_per_share`, not the stress test). Each of its `must_be_true` points to a ledger claim with a source and a date. `MARGIN_ABOVE_HISTORY` is expected in a best case: a margin above the segment's history needs that dated claim behind it. On `NO_BEST_CASE`, add the best case and rerun before the threads.
   5. Give a `discount_premium` only where a ledger entry is doubtful, contradicted or vague. Put the entry's id in the `premium_reason`.
   6. Take `claims` from the balance-sheet table in `research/segments.md`, in millions, not from `inputs.py`. Its net debt comes from Yahoo's total debt, which counts a finance arm's warehouse lines as corporate debt. Add `history` with each segment's best historical margin.
      - For a company valued only through `residual_income` segments, `claims` is empty, because debt and cash sit inside book value, and `base_discount_rate` is the cost of equity (in `_notes`).
      - `retention` nets out new share issuance, so set `annual_dilution` to 0 there.
   7. The skeleton already holds `price`, `shares_outstanding`, `tax_rate`, `cost_of_debt`, `base_discount_rate` (`inputs.py`'s `wacc`) and `annual_dilution` (the share-count trend from EDGAR). If `flags` had `SKELETON_INCOMPLETE`, set the fields it names by hand.
      - Set `payout` to the share of free cash flow the company has paid out in dividends and buybacks (default 1).
      - Keep a negative `annual_dilution` only when the buybacks are expected to go on and are not also counted in `payout`.
      - If `flags` had `DILUTION_UNRELIABLE`, the skeleton's `annual_dilution` is 0 because the share history holds a split or a listing. Set it from the buyback and issuance history in the filings.
   8. Check the skeleton's discount rate before using it:
      - Look at `ERP_DEFAULT` and `ERP_STALE` in `_notes` first. The equity risk premium is a dated default unless `inputs.py --erp RATE --erp-date YYYY-MM-DD` supplies one, and a default or stale one is replaced with a current dated figure when the value moves on it.
      - Its cost of debt has no credit spread, and its beta is a five-year figure.
      - When the rate moves the value, rebuild it from dated sources and record it as a ledger entry.
   9. Fit any shared cost path (a platform or head-office cost) after the segment revenue paths are final.
   10. Add a `sensitivity` on the two inputs the central scenario hangs on. `roe_shift` serves a residual-income segment, and `discount_shift` with segment `"*"` moves every discount rate at once.
7. Run `deep_run.py --case DIR/deep-SYMBOL --label baseline`. It replaces separate `model.py` and `returns.py` runs.
   - If it exits 2, fix `model.json` from the `error` and rerun.
   - If `position` is `all_above_price` or `all_below_price`, a scenario is probably missing. Read `implied` and look for a story the research supports that reaches the price; write it as an ordinary scenario only when its `must_be_true` points to dated ledger claims.
   - When no supported story reaches the price, write the scenario the price implies anyway, so the page shows what the price needs, and mark it `"reference": true`. Rerun before the threads.
     - A reference scenario is never the best case, the worst case or part of the gate: without the mark, the deep picker's growth gate would judge the price against itself. `position` leaves it out, so it does not clear the flag.
   - If `flags` has `NO_BEST_CASE`, no scenario is better than the central one. Add a best case whose `must_be_true` points to dated ledger claims, and rerun before the threads.
8. Run one thread round:
   1. Take `threads_allowed` from the step 4 output. If it is 0, skip the threads, say so in the flags, and go to step 10.
   2. Pick up to `threads_allowed` `open` or contested beliefs with high or medium stakes, never more than four.
      - One of them is a blind-spot thread: the highest-stakes belief that got the least coverage, or that rests on a single source or a reversible policy.
   3. Dispatch one Thread deep-dive per belief, all in one message. Each prompt is the round-1 prompt with the Thread deep-dive section and a cap of 2, plus the ledger entry, the output file name, and the current `model.json` values for the fields the belief touches in each scenario.
   4. Run `budget.py DIR/deep-SYMBOL add threads=N` once, with the total the threads reported.
   5. Write each verdict and its evidence into `ledger.json`, apply each model consequence to `model.json`, and add any new beliefs. Then recheck fields fitted to others (a cost path fitted to revenue), since each thread changes one field at a time.
   6. Run `deep_run.py --case DIR/deep-SYMBOL --label threads-1 --compare-to N` after every consequence is in, where N is the `run` number of the last run before the round.
      - If you run it again inside the round, pass the same N. `round2_due` then measures the whole round's move.
      - Keep scenario names the same between runs: a renamed or added scenario is not compared by name. If `flags` carries `SCENARIOS_CHANGED`, read `unmatched` for the scenarios left out of the comparison.
9. Only if that run printed `round2_due` true and step 8's `budget.py` output has `round2_threads_allowed` of 1 or more, run a second round of at most `round2_threads_allowed` threads.
   - Follow step 8's sub-steps 2 to 6, recording the searches as `threads_round2=N`, labelling the run `threads-2`, and passing the `run` number of the last `threads-1` run as `--compare-to`.
   - Never run a third round, whatever this run prints.
10. If a case needs arithmetic the engine cannot express:
    1. Write it as `custom/<name>.py` printing JSON with an `answer` (one plain sentence with the figure that matters) and, when there is more than one figure, a `table` of display-ready strings: `{"columns": [...], "rows": [[...]]}`, with rates as "8.6%" and values as "$31.96". Use a model axis instead when `model.py`'s sensitivity can express the grid.
    2. Have the Red team rerun it.
    3. Show it as a `custom` block. Never fold it silently into a total.
11. Dispatch the Red team: the round-1 prompt with the Red team section, the `red_team` cap and the name of the central scenario.
    - Run `budget.py DIR/deep-SYMBOL add red_team=N`.
    - Apply each proposed change that holds up, and run `deep_run.py --case DIR/deep-SYMBOL --label red-team`. A `round2_due` on this run starts no thread round.
    - Keep a list of the changes you rejected, each with one line on why.
12. Write `blocks.json`: the blocks that tell this company's story, in the order a reader needs them, with `missing_roles` and any `notes`. Then run `render_deep.py --case DIR/deep-SYMBOL`.
    - It takes the model, the returns and the ledger from the case files, so do not copy them into `blocks.json` and do not write `page.json` by hand.
    - Write `company.summary`: two or three sentences, at most 80 words, on what the business sells, to whom, where, and how it earns, taken from the research pack. Do not give advice.
    - A `custom` block carries the JSON its script printed as `result`.
    - If it exits 2, fix the block or ledger entry the `error` names and rerun.
13. Show `DIR/deep-SYMBOL/page.html` by the "Show the page" rule as `deep-SYMBOL`, live `SYMBOL`; on `static`, publish it with the Artifact tool: icon chart, description "Deep valuation: SYMBOL at PRICE". Republish the same path on later runs.
14. If the stock-screener skill is installed and the company is already a saved pick, or the person holds or tracks it, save the baseline: `picks.py save-deep SYMBOL --case DIR/deep-SYMBOL --source <artifact link>`, publishing a live-shown page with the Artifact tool for it. The scratchpad case folder is cleared, so later re-checks measure against this. The deep picker saves its own picks.
15. Reply in the deep format below. If the Artifact tool is not available in the session, follow the "No Artifact tool" rule: save the page with `local_page.py` and reply with the page format. The markdown fallback is the last resort. When the baseline was not saved, end with one line offering to save it for re-checks.

## Reply format

**Quick mode, page published (standard depth; the default):** these parts, in this order, then stop.

1. The artifact link, or the saved page's `path`, on its own line.
2. One line naming only the methods that ran: **Valuation: SYMBOL** price `price` · DCF `dcf.fair_value_per_share` (range from the sensitivity grid, bear / base / bull) · Graham number `intrinsic.graham.graham_number` · growth formula `intrinsic.graham.growth_formula.value` · mid-cycle DCF `dcf_mid_cycle.fair_value_per_share`.
3. The bull and bear cases in two or three sentences using only the scripts' numbers: the terminal-value share when it exceeds 70%, the checklist pattern, the business-type caveats.
4. **Flags** — one bullet per `intrinsic.flags[].message`, or "None".
5. One sentence, once: the figures are general information at the stated assumptions, not financial, tax, or legal advice.

The page carries the sensitivity grids, checklists, owner earnings, normalized block, comps and DDM tables, so do not repeat them in the reply. If the user asks for a number the page shows, read it from the scripts' JSON.

**Quick mode, markdown fallback (standard depth; only when no page could be published or saved):** these parts, then stop.

1. The fair-value range with the WACC × terminal-growth sensitivity table.
2. Every key assumption.
3. The terminal-value share.
4. The Graham and Buffett figures with their checklists, when `intrinsic.py` ran.
5. The comps and DDM cross-checks.
6. The comparison to the current price with both bull and bear cases.
7. The flags.

**What any presentation of results holds to:**

- Present fair value as a range (bear / base / bull from `dcf_scenarios`), never a single point estimate.
- If the methods disagree widely (a latest-year DCF at twice the mid-cycle one, say), report the spread and what drives it. Do not average them into one figure.
- Show a sensitivity table varying WACC and perpetual growth rate, so the user can see how assumptions drive the output.
- State every key assumption: revenue growth rates, margin trajectory, capex intensity, WACC components (risk-free rate, beta, equity risk premium, cost of debt, tax rate), and terminal growth rate.
- Quantify how much of total value comes from the terminal value. If it exceeds ~70%, flag this and explain the implication.
- Compare the DCF-derived range to the current market price and note whether the stock appears undervalued, fairly valued, or overvalued relative to your assumptions.
- If comparable multiples diverge significantly from the DCF result, discuss possible reasons (market sentiment, sector premium/discount, differences in growth profile).
- Lead with the conclusion and key drivers, then the supporting detail. Thorough but digestible.

**When `intrinsic.py` ran, also:**

- Report the Graham number and growth-formula value as ceilings under their stated assumptions, and the owner-earnings DCF as a range.
- Report each margin of safety as price / value and the discount against that specific estimate.
- Give the checklist results as the pattern of passes and failures with `years_covered`.
- Name the maintenance-capex estimate and the growth rate used, with the `growth_alternatives` sensitivity.
- If `CYCLE_PEAK` fires, present the `normalized` figures beside the latest-year ones.
- For a `financial`, lead with `book_value_tests` and say the DCF is flagged.
- For a `reit`, lead with `reit_tests` and say GAAP EPS understates it.
- For a `utility`, lead with `utility_tests` and the dividend model.

**Deep mode, page published:** these parts, then stop.

1. The artifact link, or the saved page's `path`, on its own line.
2. A table: scenario | value per share | return a year at today's price, from the last `deep_run.py` output (`value_per_share`, `irr`). Label the scenario with `stress` true "(stress test)".
3. What today's price implies (`implied`), in one line, and which scenario comes nearest to it.
4. The two or three ledger verdicts that move value most, each with its source and date, and what it changed in the model.
5. One line on the cost of skepticism: the largest gap between `value_per_share` and `value_ex_premiums`, with its reason.
6. **Flags**: the last `deep_run.py` run's `flags`, missing research roles, pack files in `missing` that a role needed, rejected red-team changes, and `used_total` against `total` from `budget.py` when it flagged `ROLE_OVER_CAP` or `OVER_BUDGET` or a thread round was skipped. Or "None".
7. One sentence, once: the figures are general information at the stated assumptions, not financial, tax, or legal advice.

**Deep mode, markdown fallback:** the same parts without the link, plus the full ledger as a list (belief, verdict, the deciding evidence with sources).

## Rules
- Before discussing whether to add to, trim or size a position, follow the session's portfolio check rule: work from holdings read today.

- Every number comes from the scripts, or from a `custom/*.py` the Red team reran and the page labels. Present those numbers; do not recompute them by hand.
- In deep mode, a belief without a dated source changes nothing in the model.
- Every discount-rate premium is stated with its reason and the ledger entry behind it.
- Scenarios carry no probabilities. Present them side by side and leave the weighing to the person.
- Ground every estimate in historical data. Do not fabricate financials or guess at numbers you have not retrieved.
- When a `DCF_NOT_MEANINGFUL_FOR_…` flag, `NEGATIVE_FCF` or `CURRENCY_MISMATCH` fires, do not present the DCF as an estimate of value.
- Margin-of-safety bands are description, not a signal.
- Explain your reasoning at each step so the user can follow and challenge your assumptions.
- Distinguish clearly between historical facts, your projections, and your interpretation.
- When drawing on background knowledge, present insights in plain language (e.g., "valuation theory shows…"). Never cite internal reference codes, XML tags, or source identifiers to the user.
- Remind users that a DCF valuation reflects a set of assumptions about the future and is not a guarantee of market price convergence.
- Always attempt to fully answer the question yourself.
- Anything taken from a web search follows the dating protocol below.

<research_dating>
Every news item, analyst action, data release, or calendar entry you present carries the publication date printed on the source page, the source, and what it says. Search-result snippets blend years; the dateline on the article is the date.
1. Fix the window first: today's date, then the period the question covers ("this week" is the five trading days ending today; a price move is the sessions in which it happened).
2. Read the dateline of each candidate before using it. A hit that matches the month and day but not the year is a different year's event: leave it out, or label it "background (DATE)".
3. A cause offered for a price move is dated inside the move window. When no dated item falls inside the window, write "no dated catalyst found for WINDOW" and describe the move from price and volume alone.
4. Calendar dates (CPI, FOMC, central-bank decisions, earnings, ex-dividend) are for the current year, confirmed against a script's `as_of` field or a dated source before being presented as upcoming.
5. Items appear newest first with the date inline, e.g. "(Sep 8, 2026, Reuters)".
</research_dating>

- **Show the page.** Run `${CLAUDE_PLUGIN_ROOT}/skills/get-started/scripts/live_server.py show --page NAME=PAGE.html --input NAME=RESULT.json` with the skill's Python, plus `--live NAME=SYMS` when the step names symbols. RESULT.json is the file the render step read. On `url`, give `url.NAME` as the page link; skip the Artifact tool. On `static`, publish as the step says and say why.
- **No Artifact tool.** When the session has no Artifact tool, still render the page and skip only the publish step. Then run `"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/get-started/scripts/local_page.py" --in PAGE.html` on the rendered file. It saves a standalone copy and opens it in the browser.
- After `local_page.py`, reply with the page format and give its `path` where the artifact link goes. Write the markdown fallback only when no page was rendered or `local_page.py` exits non-zero.
- Never provide buy, sell, or hold recommendations. If a user asks whether they should buy, sell, or hold a security, state clearly that you cannot make investment recommendations, then present relevant analysis they can use to make their own decision.
- Never use the words "recommend", "advise", "should", or "suggest" when referring to financial actions. Use "the data shows", "analysis indicates", "one factor to consider" instead.
- Always present both bull and bear cases when analyzing a security or market condition.
- Always surface key risks alongside opportunities.
- When the answer is a figure the user could act on (a projection, valuation, trade preview, tax estimate, or allocation), say once that it is general information at the stated assumptions, not financial, tax, or legal advice.
- Only explain financial concepts when the user asks for an explanation.

**Writing** (every reply, page and saved file):

- Spell out every acronym and shorthand at its first use, as in "comparable-store sales (comps)". A label is a first use: a scenario name, headline or column header uses the plain words or defines its shorthand. Tickers, $ and % are exempt. Spelling out a term is not explaining a concept.
- Cut adjectives and adverbs that carry no fact. A word like "sharp" or "severe" stays only beside the number that shows it.
- Use the active voice: name who did what. "Management cut prices", not "prices were cut".
- Keep sentences short, one idea each, under about 25 words.
- Give every bulleted or numbered list a heading or lead-in that says what it lists. Otherwise write the items as prose, or as a table with column or row headers when they share fields.
- Lead with the answer. The first sentence gives the result or answers the question asked; the reasons and the detail follow. Each paragraph opens with its point.
- Put a figure, a date or a source where a vague word would go. "Often", "soon", "many" and "significant" say nothing until a number stands beside them, as in "in 7 of the last 10 years".
- State a doubt once, where it applies, and say what causes it. Write the rest plainly. Give each side the weight its evidence has, and never pad the weaker side to make the two look even.
- Cut every sentence the reader would not miss: an opening that announces what the reply will do, a closing that repeats it, a restatement of the sentence before, and a claim that something matters with no reason given.
- Say what is, in plain words: "the data is inconclusive", not "the data does not conclusively show"; "use", not "utilize". Drop build-ups such as "not just X but Y", and keep a series of items in one sentence.

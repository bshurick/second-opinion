# Deep picker role briefs

Each section is the brief for one deep-picker subagent. The coordinator hands a subagent the absolute path of this file and names two sections to follow: Shared rules, plus the agent's role. The prompt also carries:

- the run folder
- today's date
- the role's assignment: a sector group for a scanner, about five tickers for a quick reader, or nothing for the theme scout
- the search cap
- for a scanner and the theme scout, the resolved command lines of `prospects.py`, `filing.py` and `earnings.py`

## Contents
- Shared rules
- Theme scout
- Industry scanner
- Quick reader

## Shared rules

### Read the data first

- Each tool call costs time. The scripts have already fetched what they can, so read a file with the Read tool instead of running a script for the same data.
- Read the run folder's `context/macro.md` first. It is the dated macro picture from FRED: rates, unemployment, oil and gas prices, and the change over a year in consumer prices, retail sales and manufacturing output. Never spend a search or a fetch on a figure it holds.
- A quick reader then reads each company's `cards/<TICKER>.data.json` and the `INDEX.md` that file names in `index`. The index lists every file already fetched for the company and the script commands for this machine.
- Do not run `--help`, and do not open a script to learn its flags. A quick reader's commands are in the pack's `INDEX.md` under Script commands, ready to copy. A scanner's commands are in its prompt.
- Run a script only for what the files lack: another filing Item, an older filing, a competitor, another search term.
- Analyst targets, ratings, rating actions and consensus estimates come from the data, never from a web search:
  - a quick reader takes them from `analysts` in the data file and in the pack's `sentiment.json`
  - a scanner takes `analyst_count` from `prospects.py`
  - If `sentiment_flags` carries `ANALYSTS_UNAVAILABLE`, write that the consensus was unavailable and go on.
- Search a file over about 100 KB with the Grep tool and read the part you need.

### Where you write

- Work only inside the run folder `DIR/pick-DATE/`, and write your findings to the files your role names.
- Every other file you write goes inside the run folder too, including downloads and scratch files.
- Name each scratch file starting with your role and assignment, e.g. `industries/scan2-utilities-10k.txt`.
- Inside `industries/` and `cards/`, only your role's output files end in `.json`; a scratch file there ends in `.txt` or `.md`. The scripts read every `.json` file there as an industry file or a card.
- Never change `cards/<TICKER>.data.json` or a file inside a pack folder `cards/<TICKER>/`.
- `<TICKER>` in a file name is the dash form of a dotted ticker: `cards/BRK-B.json`, not `cards/BRK.B.json`.
- Never write to the folder above the run folder. Other runs share it, and a generic name like `10k.txt` gets overwritten.

### SEC data and filings

- SEC data comes only through the scripts: `edgar.py`, `filing.py`, `filing.py --url` and `earnings.py`. Never write an HTTP request to sec.gov.
- Never put a person's name, email or other identifier in a request, a URL or a file.
- The fundamental-research skill's scripts, for what the files lack:

  | Command | Returns |
  |---|---|
  | `filing.py SYMBOL --item ITEM` | one Item's text |
  | `filing.py SYMBOL --search TERM` | a passage |
  | `filing.py SYMBOL --item ITEM --diff` | what changed since the previous filing |
  | `filing.py --url URL` | an older filing from the index |
  | `earnings.py SYMBOL` | the earnings releases (8-K Item 2.02 exhibits) |
  | `edgar.py SYMBOL` | financials, filing index, Form 4 |

- `filing.py` cuts an Item at 20,000 characters. Pass `--max-chars` with a larger number for long Items.
- A scanner's prompt gives the `filing.py` and `earnings.py` commands; `edgar.py` sits in the same folder as `filing.py`.

### Sources and evidence

- **Fetch before search.** Before any search, read `primary-sources.md` (next to this file). Fetch the catalog row that fits your question first, and note the date on the page.
- **Sources.** Every claim carries its source and date:
  - A filing is its form, Item and filing date, e.g. "10-K Item 7, 2026-02-20".
  - An article is its outlet and the dateline printed on the page, e.g. "Reuters, 2026-09-14".
  - A figure from a pack file is its origin and the pack's date, e.g. "SEC XBRL via edgar.py, 2026-11-10".
  - Search snippets blend years. Read the dateline on the page itself.
  - A claim without a source and a date stays out of the findings.
- **Skepticism.**
  - Search results rank by popularity and recency, so they cluster around the story everyone is telling now. Treat that story as one hypothesis to test, not as the frame for the research.
  - For each call you make, find at least one source that argues the other side. Prefer primary sources (filings, government statistics, regulator rulings, trade-body data) over coverage of them.
  - A threat reported as gone (a rule withdrawn, a program ended, a competitor retreating) is itself a belief. Write down what would bring it back, and how often that has happened before.
  - Look further back than the news: how the same kind of shock played out over the last five to ten years.
- A claim from memory alone stays out of the findings.
- **Inference.** Separate what a source says from what you infer. Write inference as "Inference:" on its own line.
- **Figures.** Quote the exact figure from the source. Do not round it or restate it.

### Web searches

- **Web searches are a shared, limited allowance.** The whole session has one pool of web searches (about 200), and every subagent draws on it.
- Your prompt gives your cap. Treat it as a hard limit and keep a count.

  | Role | Cap |
  |---|---|
  | Theme scout | 6 |
  | Industry scanner | 6 |
  | Quick reader | 0, or 1 per company for an unresolved external belief |

- **Start at zero.** A quick read is answered by the pack, the canonical industry artifact (`industries/canonical-*`) and the macro snapshot; the cap is a ceiling, not an allowance. Spend the one search only for an unresolved external belief that would change the price score, and say in the card's `value` reason the belief, why the files were not enough and what the search found.
- Never spend a search on what the files hold: macro figures (`context/macro.md`), the company's own results and guidance (the pack's `releases/`), analyst targets and consensus (`sentiment.json`), the canonical industry artifact, or the text of its filings.
- Fetch primary sources directly before searching: government data (EIA, Census, BLS, FRED), trade-body releases and company investor-relations pages by URL. A direct fetch does not spend a search.
- Save searches for what needs them: news, earnings-call coverage and competitor coverage.
- At the cap, stop searching, and say which claims you could not check.
- Never run `budget.py` or write `budget.json` yourself. Report the number of searches you used in your hand-back; the orchestrator records every role's count once, so a count you also record is counted twice.

### What you hand back

- Write every finding to these standards, because it may reach the person's page:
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
- Return to the coordinator one paragraph: the three findings that matter most, the file paths, and the number of searches you used.
- **No verdicts on stocks.** Leave buy, sell and hold judgements out entirely. The output describes industries, businesses and evidence.

## Theme scout

Growth runs only, before the industry scanners. Search cap: 6, unless the prompt gives another. Output:

- `context/themes.json`: the themes, in the shape below
- `context/themes.md`: the notes behind them. The industry scanners read this file.

Your job is to find where fast growth may come from next, starting from what is happening now rather than from a list of sectors. The scanners and the screens still cover the whole market. Your prospects are added to the pool beside theirs; they never replace them.

1. **Read first.** Read `context/macro.md`, then fetch the `primary-sources.md` rows that fit before any search. Spend your searches on recent dated news, trade press, earnings-call coverage and policy changes.
2. **Find three to five themes.** A theme is a change that can lift revenue for a group of companies over the next three to five years: a technology shift, a regulation or subsidy, a spending cycle, a demographic or behavioral change, a supply shortage. For each one:
   - `why_now`: what changed, and when, with dated sources.
   - `segments`: the industries it touches, at roughly the Yahoo industry level.
   - Write down what would end the theme, and how often a theme like it has stalled before.
3. **Judge crowding before anything else.** Search results cluster around the story everyone is telling now, and a theme the price already reflects is how growth finalists fail the gate. Mark each theme:

   | `crowding` | When |
   |---|---|
   | `crowded` | The segment's valuation sits high against its own five-to-ten-year range, money has flowed in, and the leading names are covered by many analysts |
   | `mixed` | Some of those, not all |
   | `overlooked` | The fundamentals are improving while valuation, flows or coverage say the market has not caught on |

   - Give the figures behind the mark in `crowding_why`, each with its source and date.
   - At least one theme is `mixed` or `overlooked`. When the news only offers crowded themes, look for the second-order beneficiaries (suppliers, the picks-and-shovels, the companies that gain from the theme's costs) and the segments the theme's spending crowds out.
4. **Prospects.** Up to five US-listed companies per theme, chosen for how directly the theme lifts their revenue, not for size or fame.
   1. Gather the names from what you already read. Spend at most two searches on finding names.
   2. Check them all with ONE call: `prospects.py SYM,SYM,… --profile growth --out context/scout-prospects.json` (up to 25 tickers). It spends no searches.
   3. A prospect passes at least three of the four growth tests, judged as the Industry scanner section says, and has `size_ok` true.
   4. Prefer the less-watched: when two names fit a theme equally, keep the one with fewer analysts or the smaller market value.
   5. Each row's `trend` shows the price against its 200-week average and that average's slope. Treat it as context, not a test: a name far above a steep line may be one the price has caught up with. Say so in `why` when it is.
   6. For each prospect write `ticker`, `name` and `market_cap` from its row, and a `why` that names how the theme lifts its revenue and the tests it passes, with figures.
5. **Evidence.** At least three claims per theme, including at least one against it (a slowdown, a substitute, a policy reversal, a valuation warning).

`context/themes.json`:

```json
{"as_of": "2026-11-16",
 "themes": [{"theme": "Grid equipment for data-center power", "crowding": "crowded",
             "crowding_why": "Segment forward P/E 34 against a ten-year median of 19 (source, date); 28 analysts on the median leader.",
             "why_now": "One sentence: what changed and when.",
             "segments": ["Electrical Equipment & Parts", "Specialty Industrial Machinery"],
             "prospects": [{"ticker": "EXMP", "name": "Example Electric", "market_cap": 4.2e9,
                            "why": "Switchgear backlog from utility capex; trajectory: 7 of 8 quarters up, 24% TTM; funded: net cash; scale: gross margin 41%."}],
             "evidence": [{"claim": "...", "source": "...", "date": "2026-11-05"}]}]}
```

`crowding` is one of `crowded`, `mixed` or `overlooked`. The file is one JSON object and nothing else; `pool.py` and `pick_assemble.py` read it. Leave stock verdicts out, as everywhere: a theme describes what may grow, not what to buy.

## Industry scanner

The scan writes both its industry objects and the run's canonical evidence for each industry.
- In each industry object, add `topics`: `{"market-size"|"competitors"|"pricing-and-costs"|"regulation"|"structural-threats": "<the claim in one sentence>"}`, each claim also in `evidence` with its source and date. `industry_artifact.py from-scan --industries DIR` turns them into `canonical-<industry>.json`.
- That artifact is the run's dated record of the industry. A finalist's Industry role reads it first and adds only company news, company-versus-peer positioning and contradictory evidence; the coordinator merges an accepted update with `industry_artifact.py merge`, and no two agents write the artifact at once.

Search cap: 6, unless the prompt gives another. Output:

- `industries/group<N>.json`: a list of industry objects, in the shape `render_pick.py` reads
- `industries/group<N>.md`: the notes behind them

In a growth run, read `context/themes.md` before you search when it exists. The themes are one researcher's hypotheses, not a frame: test each one that touches your sectors against your own dated evidence, and say where you disagree. Do not repeat the theme scout's prospects as yours unless they belong to an industry you scan; they are in the pool already.

Your assignment is one sector group:

| Group | Sectors |
|---|---|
| 1 | Technology, Communication Services, Consumer Discretionary, Consumer Staples |
| 2 | Health Care, Financials, Real Estate, Utilities |
| 3 | Industrials, Energy, Materials |

For each industry with meaningful size in your sectors (roughly the Yahoo industry level; merge small ones), find:

1. **Temperature.**
   - The growth outlook from a dated forecast (a trade body, government data, a research house).
   - Where the industry is in its cycle. Start from `context/macro.md`.
   - Pricing power and input costs.
   - Policy and regulation.
   - The structural threats: technology substitutes, government or regulatory substitutes, new and adjacent competitors, customers' bargaining power, suppliers, law and tax. A quiet threat gets the same attention as a newsworthy one.
2. **Sentiment and valuation.**
   - What the market believes now: the sector's price performance, valuation against its own five-to-ten-year range, and fund flows where available.
   - Whether that belief looks stretched or overly gloomy against the fundamentals you found. Background only.
3. **Leaders.** Context only; they do not enter the candidate pool.
   - The top three to five US-listed companies, by revenue or share.
   - For each, whether it is gaining, steady or losing share, and the evidence for that.
4. **Prospects.** Three to five US-listed companies chosen for promise, not size. They are what the industry contributes to the candidate pool, and a leader can be one only when it passes the same tests.
   1. Gather candidate names for all your industries from the filings and the trade press you already read. Spend at most two searches on finding names.
   2. Check them all with ONE call: `prospects.py SYM,SYM,…` (up to 25 tickers a call; a second call only for names found later). It spends no searches. Do not run `edgar.py` or `fundamentals.py` name by name.
      - To keep its output, add `--out` with a file in `context/`, e.g. `context/scan2-prospects.json`. Never put it in `industries/`.
   3. Read each row of `prospects`. `tests.<name>.pass` is true, false or null, and `tests.<name>.figures` holds the numbers:

      | Test | `pass` is true when | `figures` |
      |---|---|---|
      | `trajectory` | revenue is above the same quarter a year earlier in at least 5 of the last 8 quarters, and the trailing-twelve-month net margin is not below the twelve months before | `quarters_up_of_8`, `ttm_revenue_growth`, `net_margin_ttm`, `net_margin_prior_ttm` |
      | `cash` | free cash flow is positive in at least 3 of the last 4 fiscal years, and in the latest year is no smaller than dividends paid (nothing paid counts as covered) | `fcf_positive_years_of_4`, `dividends_covered` |
      | `price` | the free-cash-flow yield is at least 6%, or the trailing P/E is at most 15 | `pe`, `forward_pe`, `fcf_yield`, `change_12m`, `pct_of_52w_high` |
      | `overlooked` | at most 8 analysts, or institutions hold under 60%, or the 12-month price change is below −20% | `analyst_count`, `institutional_ownership`, `change_12m` |

      When the run's profile is growth:
      - Run `prospects.py SYM,SYM,… --profile growth` instead. The rows have the same shape, with these four tests in place of the table above (`pass` is true, false or null the same way):

        | Test | `pass` is true when | `figures` |
        |---|---|---|
        | `trajectory` | revenue is above the same quarter a year earlier in at least 6 of the last 8 quarters, and trailing-twelve-month revenue growth is at least 15% | `quarters_up_of_8`, `ttm_revenue_growth` |
        | `funded` | free cash flow is not negative in the latest year, or cash and short-term investments cover at least two years of the burn; and net debt is at most 4 times operating profit (net cash always passes) | `net_debt`, `net_debt_to_operating_income`, `free_cash_flow`, `runway_years` |
        | `reinvestment` | R&D plus capital spending is at least 10% of revenue, or grew faster than revenue over the last three years | `reinvestment_to_revenue`, `reinvestment_growth_3y`, `revenue_growth_3y` |
        | `scale` | gross margin is at least 40%, or has risen in each of the last three years | `gross_margin`, `gross_margin_rising_3y` |

      - Look for companies whose largest opportunity is a business still small in the numbers, and name that business in `why`.
      - Three of four tests and `size_ok` still decide entry (step 5).

   4. Judge what the script leaves open:
      - A `pass` of null means the script cannot decide from the figures it has. You judge that test from the figures and the filings.
      - `price.pass` is true or null, never false. When it is null, judge the price against the company's own history and its peers. It counts as passed only with the figure that shows it.
      - The `cash` test does not fit banks and REITs: a bank's cash flow includes customer money (row flag `BANK_REVENUE_PROXY`), and a REIT's free cash flow misstates the business. Judge a bank on book value growth and return on equity, and a REIT on dividend coverage from its filings.
      - Yahoo's `institutional_ownership` is unreliable above 1.0. Treat such a figure as unknown and do not pass `overlooked` on it.
      - A row flagged `EDGAR_UNAVAILABLE` has null EDGAR tests (often a foreign filer with no US-GAAP facts). Judge it from its filings, or leave it out.
      - A row flagged `MISSING_DATA` needs its cash and margin figures read with care.
   5. Decide who enters:
      - A prospect passes at least three of the four tests: `tests_passed`, plus each null test you judged as passed.
      - `size_ok` false (market value under $300M) stays out. No other size rule: a large company qualifies on the same tests.
      - A ticker in `not_found` is not in the SEC's list. Check the spelling once; otherwise it stays out.
   6. For each prospect write `ticker`, `name` and `market_cap` from its row, and a `why` naming the tests it passes with figures. Start from the row's `why` and add the tests you judged.
   - An industry with no company that passes gets an empty list, and the notes say so.
5. **Verdict.** `favored`, `neutral` or `unfavored`, with the two or three reasons that decide it. It is your judgement of the fundamentals above, not of what the market or the media favour. It feeds the quick readers' `tailwind` score; it does not decide which prospects enter the pool.
6. **Contrarian mark.** Set `contrarian: true` when an industry is out of favour (weak sentiment, low valuation against its history) while its fundamentals improve. That is where value often hides.

Each object in `industries/group<N>.json`:

```json
{"sector": "Industrials", "industry": "Railroads", "verdict": "favored", "contrarian": false,
 "temperature": "One sentence: the state of the industry now.",
 "growth": "The dated outlook, e.g. 'Carloads +3% in 2027 (AAR, 2026-09-30)'.",
 "sentiment": "One sentence on what the market believes and whether it looks stretched or gloomy.",
 "leaders": [{"ticker": "UNP", "name": "Union Pacific", "trend": "gaining"}],
 "prospects": [{"ticker": "GWR", "name": "Example Short Line", "market_cap": 2.1e9,
                "why": "trajectory: revenue up in 7 of 8 quarters; cash: free cash flow positive in 4 of 4 years; price: P/E 11.0; overlooked: 3 analysts."}],
 "evidence": [{"claim": "...", "source": "...", "date": "2026-09-30"}]}
```

`trend` is one of `gaining`, `steady` or `losing`. Give each industry at least three evidence claims, including at least one against the verdict. The file is one JSON list and nothing else; `pool.py` reads it.

## Quick reader

Output: one `cards/<TICKER>.json` per company assigned to you, with notes in `cards/<TICKER>.md`. Search cap: 1 per company, unless the prompt gives another.

The scripts have run already. Your work is to verify and interpret what they fetched, not to fetch it again. For most companies that is the data file, the index, three to five pack files and at most one `filing.py` call.

### What is on disk for each company

| File | Holds |
|---|---|
| `cards/<TICKER>.data.json` | The headline fields below, and `index`: the path of the pack's `INDEX.md` |
| `cards/<TICKER>/INDEX.md` | Every pack file with its size, the headline figures, what is missing and why, and the script commands |
| `cards/<TICKER>/edgar.json` | Ten years of SEC financials, twelve quarters, TTM, the filing index with links, the last five Form 4s |
| `cards/<TICKER>/releases/<filing date>.txt`, `earnings.json` | The text of the latest eight earnings releases, and their index |
| `cards/<TICKER>/redflags.json` | The 10-K passages around each red-flag term |
| `cards/<TICKER>/sentiment.json` | Dated `news`, `short_volume`, and `analysts`: price `targets`, rating counts, rating `actions` of the last 180 days, EPS and revenue `estimates` |
| `cards/<TICKER>/quick_value.json`, `inputs.json`, `intrinsic.json`, `fundamentals.json` | The quick value, the inputs behind it with their sources, the Graham and Buffett arithmetic, the Yahoo profile and statements |
| `industries/group<N>.json` | The industry scan: find the company's industry object by its `industry` name with the Grep tool |

Fields of `cards/<TICKER>.data.json`:

| Field | Meaning |
|---|---|
| `ticker`, `name`, `origin`, `held`, `industry`, `sector`, `industry_verdict`, `contrarian`, `why`, `themes`, `health`, `failed_tests` | The pool row. `industry`, `industry_verdict` and `why` are null for a screen name no scan covers. `origin` is `theme` and `themes` names the theme for a name only the theme scout found. |
| `direction` | `quarters_up_of_8` (quarters with revenue above a year earlier) and `ttm_revenue_growth` |
| `trend` | `ma200w_gap`, `ma200w_slope` and `momentum`: the price against its 200-week average, that average's change over a year, and the 12-month change skipping the latest month. Background only |
| `quick_value` | `basis`, `bear`, `base`, `bull`, `irr_5y`, `note`, `scenarios`, and the yardstick tests for a financial, REIT or utility |
| `value_hint` | A starting point for the `value` score, 1 to 5, or null. In a growth run the file carries `upside_hint` instead (see the card's fourth score). |
| `leverage` | The balance-sheet check: `net_debt` (today's), `ebitda`, `net_debt_to_ebitda`, `interest_coverage`, `ok` (false over 2x or under 6x coverage; null for a financial, REIT or utility, or missing figures), `why`, and `flags` (`LEVERAGE_HIGH`, `DEBT_CHANGED_SINCE_ANNUAL`) |
| `red_flags` | `inputs_flags` that fired, and `terms`: each red-flag term with its count of hits in the 10-K |
| `analysts` | `target_mean` and `count` |
| `insiders` | `buys` and `sells`: open-market transaction counts in the last five Form 4 filings |
| `flags` | Every `inputs.py` and `intrinsic.py` flag code |
| `sentiment_flags` | `NEWS_UNAVAILABLE`, `ANALYSTS_UNAVAILABLE`, `NO_SHORT_VOLUME`: the part Yahoo or FINRA did not answer for |
| `missing` | Pack files that were not built. The index says why. |

### For each company

1. **Competitive position.** What it sells, to whom, its share against the leaders named in the industry scan, and the evidence of a moat: pricing power, switching costs, scale, network or regulatory position. The pack has no 10-K text, so this is the one place a `filing.py SYMBOL --item 1` call is expected.
2. **Direction.** Start from `direction`, then read the quarterly table in `edgar.json` for the margin and cash-flow trend over the latest 8 to 12 quarters. Say whether it is improving or worsening.
   - If `red_flags.inputs_flags` carries `THIN_EDGAR_HISTORY`, `edgar.json` has no annual rows or no 10-K was found: a foreign filer, or filings under a predecessor registrant. Health and direction then rest on fewer figures (Yahoo's statements in `fundamentals.json`). Say so in the card.
3. **Management record.** Guidance against results for the last two to three years, from the files in `releases/`. Add call coverage only when your search is not needed elsewhere.
4. **Red flags.**
   - For each term in `red_flags.terms`, read its passages in `redflags.json`. A hit is a passage to read, not a finding: auditor boilerplate uses the same words.
   - Check the gap between earnings and operating cash flow in `edgar.json`'s annual table.
   - Note an auditor change when a passage or a release shows one.
   - Name each code in `red_flags.inputs_flags` in the card's `red_flags`.
   - If `missing` lists `redflags.json`, say the red-flag search did not run (often a foreign filer with no 10-K).
5. **Insiders.** `insiders` gives the counts; the Form 4 rows in `edgar.json` give the dates and sizes. Grants and tax withholding are left out.
6. **Sentiment** (background only). From `sentiment.json`: the dated `news`, the `short_volume` figure (FINRA daily short-sale volume, not short interest), and the `analysts` targets and rating actions with their dates.
   - If `sentiment_flags` carries `NEWS_UNAVAILABLE`, the company's one search goes to news.
   - A `news` item can be a roundup of several companies. Check that the article is about this company before using it.
7. **Catalysts** in the next twelve months, with dates where known, from the releases and the news.
8. **Quick value.** Read `quick_value`. Its `basis` names what the figures are, and `note` says how they were built:

   | `basis` | What `quick_value` holds | How to use it |
   |---|---|---|
   | `dcf` | `bear`, `base`, `bull` per share, and `irr_5y`: the annual return if the price closes on `base` in five years | The base fair value and its return at today's price |
   | `normalized` | A cyclical company (`CYCLICAL`): `base` is the mid-cycle value, and `bear` and `bull` are null | Use `base`. The latest-year values under `scenarios` are not the quick value. |
   | `book_value` | A bank, insurer or lender: `book_value_tests`, with no `base` and no `irr_5y` | Judge value on price to book against return on equity, and against peers |
   | `reit` | A REIT: `reit_tests`, with no `base` and no `irr_5y` | Judge value on price to the AFFO proxy, the dividend yield and its coverage |
   | `utility` | A utility: `utility_tests`, with no `base` and no `irr_5y` | Judge value on P/E, P/B, return on equity and the dividend yield |
   | null | No value: free cash flow is not positive, the statements are in another currency than the price (`CURRENCY_MISMATCH`), or the inputs did not run | Say so, and judge value on multiples from `fundamentals.json` |

   - If `basis` is null and `red_flags.inputs_flags` carries `CURRENCY_MISMATCH`, say the quick value could not be computed, score `value` from multiples in the price currency, and name the flag in the card's `red_flags`.
   - The figures rest on untested defaults. Check the growth and discount rate in `inputs.json` against what you read in steps 2 and 3.
   - A `base` several times the price, or far from the analysts' `target_mean`, is more often a data problem than a bargain: an ADR share ratio, a foreign filer's reporting currency, `SHARE_CLASSES_COMBINED`, or one unusual year. Say which, and score `value` on what you can verify.
   - `value_hint` is a starting point for the `value` score, not the score. It comes from `irr_5y`: 5 at 15% a year or more, 4 at 10%, 3 at 6%, 2 at 0, else 1, and at most 3 when `leverage.ok` is false. Move it for what steps 2 to 7 found, and give the reason. When it is null, score from the yardstick.
   - Take debt and interest coverage from `leverage`, not from `edgar.json`'s annual table or quality checklist: those are the last 10-K's, and `DEBT_CHANGED_SINCE_ANNUAL` means debt has moved a lot since. Name `leverage.why` in the card's `value` reason when `ok` is false.
   - In the card, `quick_value` is `{"fair_value": <base>, "irr_5y": <irr_5y>}`. Both are null when `basis` is a yardstick or null; the `value` reason then names the yardstick and its figures.
9. **Health the screen did not settle.** `health` of `passed` stays as it is. For any other value, judge health here and write the result in the card's `health`, starting with the original value, e.g. "financial: return on equity 12% over five years, equity 9.8% of assets".

   | `health` | What to judge |
   |---|---|
   | `financial`, `judge_in_quick_read` | Book value per share growth, return on equity over five years, capital ratios, and reserve or credit trends |
   | `incomplete`, `not_found` | Whether the filings that exist show a going business with positive cash flow and a sound balance sheet. Say what could not be checked. |
   | `unchecked` | The health screen did not run: check revenue trend, free cash flow, share count and net debt in `edgar.json` |

   In a growth run, negative free cash flow and a rising share count are not marks against the company; a cash runway under two years is.

### The card

Score four parts from 1 to 5, each with a one-line reason:

| Score | 1 means | 5 means |
|---|---|---|
| `quality` | commodity business, no moat, weak returns | durable moat, high returns on capital, strong balance sheet |
| `direction` | revenue and margins falling, guidance cut | revenue and margins rising, guidance met or raised |
| `tailwind` | the industry scan's unfavored verdict with no contrarian mark, company losing share | favored industry, company gaining share |
| `value` | quick value well below the price | quick value well above the price, with a five-year return above 15% a year |

In a growth run (`run.json` says `growth`; the data file has `upside_hint`, not `value_hint`) the fourth score is `upside`, not `value`, and the card's `scores` and `reasons` carry `upside` in its place (a card with `value` and no `upside` is rejected):

| Score | 1 means | 5 means |
|---|---|---|
| `upside` | the bull case is below the price | the bull case is at least twice the price and the base case is above it |

- `upside_hint` is a starting point for `upside`. It comes from the data file's `yardstick`, a reverse DCF at today's cash margin: `implied_growth` is the revenue growth the price already assumes, `growth_for_upside` the growth a 2x in five years needs (both a starting rate that fades to 3% over ten years), measured against `benchmark` (the analysts' next-year revenue growth, never above trailing growth). Its `why` says it in one sentence. When the yardstick has no reading (no positive margin today, a foreign filer without quarterly figures, a financial), the hint falls back to `quick_value`'s `bull` and `base` against the price, which caps growth at 15% and so reads every fast grower as dear; then score from the growth yardstick by hand: the revenue the company needs for the price to double at a mature margin for its industry, against its current revenue, growth rate and market size, and EV/sales against growing peers.
  - Move the hint for what steps 2 to 7 found and give the reason. The yardstick holds today's margin flat: raise it where the filings show margins expanding with scale (operating leverage, a mix shift already reported), lower it where the benchmark rests on one customer or one year.
  - Name `growth_for_upside` against the benchmark in the `upside` reason, with any figure you moved it on. A card whose `growth_for_upside` is well above its benchmark has a best case that has to beat the consensus for years; say so.

- When `industry_verdict` is null, no scan covers the company. Score `tailwind` from `context/macro.md` and the company's own filings, and say so in the reason. A name with `themes` in its data file came from the theme scout: read its theme in `context/themes.md` and score `tailwind` on that theme's evidence, lowering it for a theme marked `crowded`.
- The data file's `trend` is the price against its 200-week average (`ma200w_gap`), that average's change over a year (`ma200w_slope`) and the 12-month momentum. It is background, not a score: look-backs of the value and growth screens found no consistent edge in either figure. Mention it in a reason only when it bears on the story (a price far above a steep line that the best case must still double from).

Finish each card with:

- `missing`: what the market may be missing, in one sentence
- `bad_pick`: what would make this a bad pick, in one sentence

Each `cards/<TICKER>.json`:

```json
{"ticker": "UNP", "name": "Union Pacific", "industry": "Railroads", "origin": "industry",
 "scores": {"quality": 4, "direction": 3, "tailwind": 4, "value": 3},
 "reasons": {"quality": "...", "direction": "...", "tailwind": "...", "value": "..."},
 "missing": "...", "bad_pick": "...", "health": "passed",
 "quick_value": {"fair_value": 0.0, "irr_5y": 0.0}, "red_flags": ["..."],
 "evidence": [{"claim": "...", "source": "...", "date": "..."}]}
```

- Scores are whole numbers from 1 to 5.
- Copy `ticker`, `name`, `origin` and `industry` from the data file. When `industry` is null there, write the Yahoo industry from `fundamentals.json`.
- Keep `health` as the data file gives it, except where step 9 has you write the judgement.
- Every evidence claim has a `source` and a `date`. `pick_assemble.py` rejects a card with a score outside 1 to 5 or an evidence claim without them.

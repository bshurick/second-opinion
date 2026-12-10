# Deep research

Two modes go beyond the scripted answers. Research subagents work through primary sources and the news, so a run takes longer and uses much more of your Claude usage than an ordinary question.

## The modes

| Mode | Ask | What you get | Typical run | Needs |
|---|---|---|---|---|
| Deep valuation | *"Do a deep dive on PHM: what has to go right, and what would I earn at today's price?"* | Three to five scenarios valued by segment, each with its return at today's price and what has to be true | 8 to 11 subagents, 25 searches | SEC EDGAR |
| Deep picker | *"Find me the best opportunities right now: run the deep picker."* | A market scan and screens narrowed to three to five finalists, each with a deep valuation | 25 to 35 subagents, 127 searches | SEC EDGAR |

## What to know

- **The numbers.** Scripts do the math, and each claim or rule carries a source and date. Scenarios and assumptions are the model's judgment, so read the sources behind them.
- **The deep picker's test.** In value mode a finalist becomes a pick only if no scenario loses money over five years, dividends included, and the central scenario earns at least 10% a year at today's price. Passing means it clears the test on those scenarios, not that the return will happen.
- **Nothing is fetched twice.** The run's screens share one market snapshot, a finalist's deep pack starts from its quick reader's card, an accession's filing body is kept forever, and the industry evidence lives in one dated artifact per industry. Research roles start at zero searches and spend one only on an unresolved belief that can change the value.
- **Selectors are compared, not assumed.** The candidate page's evidence now travels with each name — the quick value's cases as annual returns at today's price, the scanner's prospect tests — and `pick_compare.py` puts the coordinator's ranking beside a deterministic price-first one and an evidence-assisted one on the same candidates. No selector replaces the current process until that comparison has been run on data it was not tuned on.
- **A rerun asks what it owes.** `pick_refresh.py` says which finalists need research (a new filing, a contradicted belief), which need only a re-price (the price moved and nothing else), and which are current; `deep_resume.py` says the same inside one valuation, from the roles' own findings. Neither runs on a schedule: a refresh is asked for.
- **The record accumulates.** Every finalist — failures included — and a predetermined control sample of the names it passed on get a forward record from the day the run was assembled; the realized return is later set beside the scenario it was valued under, one, three and five years on. Those figures say nothing about accuracy until there are enough of them.
- **The ranking is saved.** `selection.json` records the finalist ranking and, for every candidate, why it was or was not chosen, so the page shows the order that chose the finalists rather than a sum of the scores. A finalist whose deep valuation no longer matches its saved model, or that no red team saw, is not gated at all.
- **No calls.** The portfolio, property and tax reviews make no buy, sell or plan calls. The property review is not an appraisal or inspection, and the tax comparison is not a return or tax advice.
- **Your details.** Holding values, income, account names and your name stay out of every search.

## Growth mode

The deep picker has a second mode for growth stocks. Ask for *"growth picks"* or companies that could double, and the picker runs in growth mode; any other request runs the value mode above.

- **Where candidates come from.** The growth screen drops the cash and dilution tests. Each industry's prospects are tested on revenue trajectory (up year over year in 6 of the last 8 quarters and 15% over twelve months), whether the company is funded, reinvestment (R&D plus capex) and scale (gross margin). The health check fails a company only when it burns cash and holds under two years of it.
- **The quick-read score.** Growth quick reads score quality, direction, tailwind and upside, where upside is how far the best case could carry the price. It replaces the value score.
- **The gate.** A finalist becomes a pick when its best case reaches 2x today's price over the horizon (about 15% a year over five years) and the central scenario is worth more than the price. The worst case is shown on the page and is not a test, so a growth pick can lose money in its bear case. Change the multiple with `picker.growth.min_upside`, see [Configuration](configuration.md#picker).
- **The best case.** Every deep valuation, in either mode, carries a scenario better than the central one with its conditions tied to dated sources. Without one, `deep_run.py` raises `NO_BEST_CASE` and the valuation adds one before its research threads, and the Red team attacks it.
- **Kept apart.** Saved growth picks carry the style `growth`. The portfolio plan sends money to them only when you ask and never sells them. A re-check places the price against the upside price, where the best case stops reaching the multiple.

## Re-checks

Saved picks can be checked later without rerunning the research. The picks check says when a new run is due.

| Check | Ask | What it does |
|---|---|---|
| Picks | *"How are my picks doing?"* | Compares the latest quarters with each scenario and places today's price against the valuation. A notice at session start names picks due after earnings, a 15% price move or a new price level. |

## Reviews on request

Four reviews run only when you ask for one by name. No reply offers one and no setting starts one. Each takes 5 to 10 research subagents and up to an hour, and it describes what it finds without saying what to do.

| Review | Ask | What you get | Typical run | Needs |
|---|---|---|---|---|
| Portfolio review | *"Run a deep review of my portfolio: what single belief do I depend on most?"* | The beliefs your holdings and income share, with how much rests on each and what you would lose if it were wrong | 8 subagents, 40 searches | SEC EDGAR |
| Property review | *"Run a deep review of 12 Main Street as a rental. The HOA papers and inspection report are in ~/Documents/condo."* | Named scenarios from your documents and local data, the weakest input that matters most, and the break-even price | 6 subagents, 35 searches | |
| Decision review | *"Run a deep review of my trades: which were skill and which were luck?"* | Your largest trades graded without seeing the result, then sorted into skill, luck, bad luck or mistake | 10 subagents, 30 searches | Imported ledger |
| Tax plan comparison | *"Run a deep tax review: compare selling my stock awards over three years against converting to a Roth."* | Multi-year plans compared on after-tax wealth, and which assumption decides the comparison | 5 subagents, 20 searches | Imported ledger |

A saved review can be re-measured on request, with no new research.

| Check | Ask | What it does |
|---|---|---|
| Portfolio | *"Re-check my deep review"* | Re-measures each bet against what you hold then |
| Property | *"Re-check my review of 12 Main Street: rates are now 6%"* | Reruns the numbers with what changed |
| Trades | *"Re-check my decision review"* | Keeps every grade frozen and re-measures the results |
| Tax plans | *"Re-check my tax plans"* | Reruns the saved plans on your current lots and lists this year's actions |

## Making deep the default

Depth is standard by default: quick answers, with a deep run when you ask for one. Say "change depth" to make every valuation and stock pick the researched kind. See [Configuration](configuration.md#depth).

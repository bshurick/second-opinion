# Brief: what moved first — design (small change)

## Intent

The daily brief is read most days to answer "what moved?", not "what do I own?". This change puts the day's changes at the top and moves the standing picture (allocation, sectors, holdings) further down. Every section stays on the page. A later change may make the page dynamic, with a first-day layout and a day-two layout; this change only reorders sections and adds per-account figures.

## Goals

- Each account shows its day change in dollars and percent, ahead of its value and weight.
- Change-oriented sections come first: tiles, summary card, Headlines beside Accounts, Movers, Upcoming events.
- Movers rank by dollar impact and include funds, so the holding that moved the total most is never missing.

## Non-goals

- No "since your last brief" deltas, and no stored totals in `brief-last.json`. Those belong to the dynamic-summary change.
- No new tiles, and no tile swaps. Unrealized P&L stays.
- No visible "Today" / "Your holdings" section headings (approach B, not chosen).

## Anti-goals

- Hiding or dropping any "what do I own" section.
- Showing an estimated account or fund move as if it were an exact figure.

## Approaches

- **A. Reorder, plus per-account day change, plus movers by dollars (chosen).** It is the smallest change that makes the page lead with change.
- B. A plus two section headings. It gives the later dynamic work a seam, but the user preferred the simpler version.
- C. A plus "since last brief" deltas. This is the start of the dynamic work, so it is deferred to that change.

## Design

**`summary.py` — account day change.** In the per-account loop, sum `units × (price − previous_close)` (or the `day_change_pct` path) for each position, using the same quote logic the positions use. Add to each `accounts[]` row:
- `day_change`: money, or null when no position in the account has a quote
- `day_change_pct`: `day_change / (covered_mv − day_change)`
- `day_change_estimated`: true when any part comes from a proxy ETF
- An account holding only cash or money-market funds gets `0.00`, not null.

**`summary.py` — movers.**
- Rank `up` by `day_change` descending and `down` by ascending, top 3 each. The cap stays the same.
- Include proxy-priced funds. Each mover row carries `day_change_proxy` when one is set.
- `snapshot.py` fetches no news for a proxy-priced mover, because its move is the index's, not news about the holding.
- Money-market funds have zero change, so they never qualify.

**`render_brief.py`.**
- New order: tiles, summary, [Headlines | Accounts], Movers, Upcoming events, [Allocation | Sectors], Holdings, performance card, comparison, Flags.
- The Accounts card's subtitle reads "How each account moved today, with its value and share of the total."
- Each Accounts row leads with the signed day change in dollars and percent, marked "est." when estimated. Value and weight move to secondary text.
- Movers shows "est." on proxy-priced rows.
- The Movers help text changes from "by percentage" to "by dollar change".

**Docs.**
- `SKILL.md`: the markdown fallback's Accounts table gains a Day column. The Movers line says it is ranked by dollars.
- `references/how-figures-are-built.md`: the proxy sentence ("they stay out of the movers") changes. The page order description is updated.

**Tests.**
- The account day-change sum, including the estimated and cash-only cases.
- Movers ordered by dollars with a proxy fund included and no news for it.
- The render order and Accounts text.
- Re-sign the page JS digest if the shared JS changes.
- Bump the version to 1.18.4 with a CHANGELOG line, following the repo's convention.

## Left to the builder

- The exact visual treatment of the Accounts rows, which keep the existing `F.bars` look, and how the `est.` marker is styled.

## Amendment: Accounts as diverging bars (approved 2026-12-04)

The first version drew each account's share of the total as a bar and ran three figures together on each row. Readers could not tell at a glance which accounts moved.

- **Bar:** the day's dollar move on one zero axis, green to the right and red to the left. It reuses the look of the summary card's "Biggest dollar moves today" chart.
- **Right side:** the signed dollar change and percent, plus a muted "est." when the move is partly estimated. "—" with no bar when the account has no quotes.
- **Under the name:** value and share in small muted text.
- **Order:** input order, so each account keeps its place from day to day.
- **Empty accounts:** an account worth $0 that did not move is hidden, with the note "N empty account(s) not shown".
- **Tooltip:** institution, type, trading and cash, as before.
- **Approaches considered:** muting the text but keeping the weight bars (rejected, because the bar would still show share rather than the move), and the diverging bars (chosen).
- **Builder's call:** the card gets its own small stylesheet, because the summary card's chart CSS loads only when the summary has a chart.

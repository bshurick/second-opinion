# Deep research accuracy and search efficiency — design

## Intent

Improve Second Opinion's deep stock picker and deep valuation so they can run more often and produce more robust results. Selection and valuation accuracy have slightly higher priority than run frequency. The session web-search allowance is the main operational constraint.

The chosen direction is a correctness-first, evidence-adaptive pipeline. It keeps the existing economic approach and research depth, closes mechanical correctness gaps, measures whether selection works, and spends general web searches only on unresolved questions that can change value.

## What the current system already does well

These mechanisms are foundations, not work to repeat:

- Research packs fetch filings, earnings releases, analyst consensus, quick values, and red-flag passages before agents start.
- Agents read pack files instead of fetching the same company data independently.
- The picker ranks price first, checks current leverage, keeps industry diversity, and runs deep valuations in two waves.
- The valuation uses named scenarios, a dated belief ledger, research threads, and an independent red team.
- Saved-pick checks reuse the valuation baseline. They compare new reported results with scenario paths and re-price the model without rerunning deep research.

## Problems found in the review

### Selection and auditability

- Quick readers score different industry batches without shared calibration for scores 2–4.
- The coordinator's actual finalist ranking and inclusion/exclusion reasons are not persisted.
- The candidate page instead sorts by an equal-weight sum of four scores, which is not the stated price-first rule (`skills/stock-screener/scripts/render_pick.py:147`).
- Deterministic prospect-test figures are not joined into the pool. Card data does not reach the final candidate output.
- `pick_assemble.py` accepts finalist symbols without enforcing all selection invariants or checking card/data agreement (`skills/stock-screener/scripts/pick_assemble.py:130-173`).

### Historical evaluation

- `lookback.py` covers one period and uses the current ticker universe and approximations based on current market value and net debt.
- Frame assembly discards filing dates and accessions, so later filings and restatements can affect a historical screen (`skills/stock-screener/scripts/screen.py:182-199`).
- Quarter availability uses a calendar heuristic rather than actual filing dates.
- Spearman rank correlation does not handle ties. Identical returns can produce a perfect score (`skills/stock-screener/scripts/lookback.py:114-122`).
- Only passing picks persist. Gate failures and rejected candidates cannot later show whether selection discriminated well.

### Gate and valuation integrity

- A `reference` or `stress` label is trusted when excluding a scenario from a gate test (`skills/stock-screener/scripts/gate.py:166-180`). The model does not establish that a reference is price-implied or that stress combines at least two risks.
- The central scenario is whichever scenario appears first. Its identity is not explicit.
- Picker assembly requires model and returns outputs, but not the matching model input, a completed red-team run, or dated support for best-case conditions.
- Gate, re-check, and watchlist code do not share one definition of best and worst scenarios.
- Re-checks measure thesis alignment, not the original forecast's error against realized total return.

### Repeated work and lost research

- Each screen rebuilds the company universe and prices overlapping survivor pools independently.
- Each finalist's deep pack rebuilds common sources already present in its card pack (`skills/valuation/scripts/deep_prep.py:191-249`).
- The quick reader's dated evidence and notes do not flow into deep valuation; only the industry files do.
- Industry research is shared initially, but later improvements remain private to each finalist's case.
- Run folders disappear with the session scratchpad. Accession-addressed filing bodies expire after one day even though their contents are immutable.

## Goals

1. Make every gate and selection decision reproducible from persisted inputs and rules.
2. Prevent unsupported scenario labels or incomplete valuations from changing a pick verdict.
3. Create a point-in-time evaluation baseline before tuning selection rules.
4. Improve candidate recall and finalist selection with measurable, calibrated rules.
5. Preserve research quality while reducing routine general web searches.
6. Reuse immutable and still-current evidence across stages and runs.
7. Support frequent incremental refreshes without repeating full deep research.

## Non-goals

- Promising investment outperformance or treating gate passage as proof of future returns.
- Optimizing only the percentage of finalists that pass the gate.
- Changing the value or growth hurdle, floor, or upside multiple as part of this project.
- Adding scenario probabilities or changing the established scenario-based presentation.
- Requiring a paid data vendor before the local improvements can ship.
- Training a machine-learning ranker on the current small and biased sample.
- Removing the industry scanners before candidate-recall evaluation shows that their useful unique candidates are preserved.
- Changing the already-incremental saved-pick re-check path.
- Automatic trading, automatic scheduling, or automatic changes to holdings.

## Anti-goals

The work fails if it:

- Lowers search counts by dropping dated evidence or leaving high-stakes beliefs unchecked.
- Uses stale research as if it were current.
- Makes a historical result look better through look-ahead, survivorship, or tie-handling errors.
- Adds agent complexity without beating a simpler deterministic baseline.
- Weakens a downside case or adds an unsupported upside case to improve gate passage.
- Allows the page's displayed ranking to differ from the ranking that selected the finalists.

## Constraints

- SEC data continues through the existing fundamental-research scripts and EDGAR library.
- Personal identifiers stay out of research requests, URLs, fixtures, and documents.
- Tests use frozen data and no live network.
- Production scripts keep the repository's JSON output, error-code, and test conventions.
- Existing compliance language and the prohibition on buy, sell, or hold calls remain unchanged.
- Existing picker behavior remains available behind a fallback until each new mode meets its promotion criteria.
- Price-only updates use the valuation engine; they do not require research agents.
- A cache never hides a missing or partial source.

## Approaches considered

### A. Efficiency-only pass

Build one market snapshot, seed deep packs from cards, share industry updates, persist research, and reduce routine search caps.

This is the smallest project and has low modeling risk. It does not address the selection, gate, or evaluation weaknesses, so it does not meet the accuracy priority by itself.

### B. Correctness-first, evidence-adaptive pipeline — chosen

Include A's reuse work, but first establish gate integrity and a trustworthy evaluation baseline. Then improve selection behind a testable fallback and add incremental reruns.

This is more work, but it is the only option that addresses both stated priorities without assuming that fewer searches or more agent judgement automatically means better research.

### C. Structured research vendor

Add paid point-in-time fundamentals, delisted-company history, transcripts, and news feeds.

This could improve historical coverage and reduce some external searches. It adds cost, credentials, and integration work, and it does not fix selection or gate logic. Reconsider it after the local work if delisted history or transcript coverage remains a material limitation.

## Chosen architecture

The pipeline becomes:

```text
Correct model and gate inputs
        ↓
Versioned evidence and selection records
        ↓
Point-in-time and frozen-pack evaluation
        ↓
Calibrated candidate selection
        ↓
Card-seeded deep valuation with search on exception
        ↓
Persisted models, evidence, outcomes, and incremental refreshes
```

The current workflow remains the fallback. New behavior is introduced in slices that can be compared on the same inputs.

## 1. Gate and model integrity

### Scenario identity and semantics

- Add an explicit central-scenario name to the model contract. The first scenario remains the compatibility default during migration, but final picker assembly requires the explicit identity.
- Add structured `risk_ids` to scenarios. A designated severest-single-story downside case identifies one risk. A stress exemption identifies at least two distinct risks.
- Derive or validate the reference scenario against the current price using the gate's price tolerance. An arbitrary value cannot bypass a gate by carrying `reference: true`.
- Add label-flip regression tests. Changing only an unsupported label must not change a verdict.

### Evidence and completion

- Link scenario conditions and driver overrides to dated ledger entry identifiers, not only free-form text.
- Require dated support for every growth best-case condition before the picker can gate it.
- Before assembly, rerun the pure model and returns arithmetic from `model.json` and compare it with the saved outputs within a numeric tolerance.
- Require a final red-team run and no unresolved `NO_BEST_CASE` flag.
- Check that the final model input, output, returns, and run history describe the same model version.

### Shared scenario selection

Move gate-derived central, best, worst, stress, and reference selection into shared code used by:

- `gate.py`
- `track_math.py`
- the watchlist rule builder in `picks.py`

Fixtures must cover highest value versus highest annualized return, stress as the lowest scenario, references with invalid prices, and scenario reordering.

### Selection record

Create a versioned `selection.json` between quick reads and deep valuation. For every candidate it records:

- ticker and card version
- reader identifier and rubric version
- deterministic value or upside hint
- subjective score and signed score delta
- numeric adjusted annualized return or growth yardstick when overridden
- supporting and contradicting evidence identifiers
- leverage and data-quality eligibility
- feature values used by the selector
- composite rank and inclusion/exclusion reason
- any coordinator override and its reason

`pick_assemble.py` and `render_pick.py` consume this same record. The page no longer invents an equal-weight ranking.

Hard assembly checks cover a valid card, eligible leverage, card/data quick-value agreement, and a complete validated valuation. The selection step also checks the existing industry, theme, contrarian, and less-watched composition rules in their stated conditional form.

## 2. Trustworthy evaluation

### Point-in-time reconstruction

Extend the screening data path so facts retain period, filing date, accession, and form. A historical screen selects the latest eligible accession filed on or before the screen date. Quarter eligibility uses actual filing chronology rather than a universal calendar lag.

Historical valuation inputs use historical shares, debt, and cash where available. Current net debt and current market value must not be projected backward to determine the historical survivor set.

Build a historical security master for ticker changes and listings. Until delisted and acquired companies are covered, keep the survivorship limitation explicit and compare ranking variants on the same eligible universe. Do not present the result as an unbiased absolute-return estimate.

Add metamorphic tests proving that these changes cannot alter a historical result:

- add a later filing or restatement
- add later price bars
- change later shares, debt, or cash
- add a later ticker mapping

The historical survivors and ranks must remain byte-identical.

### Ranking statistics and walk-forward reports

Use tie-aware average ranks. Return no rank correlation when either vector has zero variance. Add constant and partially tied fixtures.

Evaluate the mechanical selector over multiple screen dates and common one- and three-year horizons. Report:

- benchmark-excess total return and beat share
- top-group versus bottom-group spread
- tie-correct rank correlation
- confidence or bootstrap intervals
- coverage and missing-data rates
- the same eligible universe for every compared variant

The existing one-period look-back remains labelled as diagnostic, not evidence of predictive value.

### Frozen-pack replay

Snapshot representative card packs, deep packs, industry artifacts, models, and ledgers. Run current and new orchestration against identical frozen inputs.

Measure:

- actual general web searches, separated from direct primary-source fetches
- subagent count, wall time, and tokens
- dated evidence and high-stakes-belief coverage
- missing roles and missing sources
- selection agreement and rank stability
- model-driver provenance and gate-validation failures
- searches and deep valuations per gate pass

The replay is an engineering comparison, not an investment-return backtest.

### Forward outcome records

Keep a separate evaluation store, not the user's pick store and not the alert watchlist. Record every finalist, including failures, and a small predetermined control sample of rejected candidates.

At later dates record dividends-adjusted total returns and reported fundamentals. At one, three, and five years, report:

- realized annualized total-return error against central, worst, and best scenarios
- scenario-envelope coverage
- benchmark-excess outcomes
- pass-versus-fail separation
- rejected-control versus selected outcomes

These reports accumulate evidence over time. The implementation must not claim an accuracy improvement before sufficient forward evidence exists.

## 3. Candidate discovery and finalist selection

### Preserve deterministic evidence

Join saved `context/*prospects.json` rows into `pool.json` so test counts, figures, and flags survive through the card and selection stages.

Keep industry-fair trimming. Prospect-test strength may inform the selector, but it must not silently restore sector crowding. Include near-miss and multi-preset discovery experiments before removing any top-down discovery role.

### Calibrated selection

Add a compact cross-candidate evidence table and one comparison step that sees all shortlisted cards. Its job is to make scores comparable across batches, not to do new research.

Readers retain the ability to override a deterministic hint, but an override needs a numeric adjusted measure, a dated reason, and an explicit score delta. No fixed override cap is imposed until replay evidence supports one.

Evaluate at least these selectors on identical candidates:

1. the current coordinator process
2. a simple deterministic price-first baseline
3. the calibrated evidence-assisted selector

Keep the existing leverage, industry diversity, theme concentration, and two-wave failure-swap rules unless the evaluation identifies a problem with them.

### Quick-read breadth experiment

Test deterministic pre-ranking followed by quick reads of a smaller shortlist with reserved industry and diversity slots. Compare candidate recall and finalist quality against the current 40-name read before making a smaller pool the default.

### Selection preflight

Extend quick-value outputs so bear, central, and bull cases all have comparable annualized-return measures at today's price. Use these with the existing growth reverse-discounted-cash-flow yardstick to identify candidates whose deep-gate arithmetic is plausible.

This is a ranking aid, not a second hard gate. A crude quick model must not silently reject a company that deeper evidence could revalue.

## 4. Research reuse and search on exception

### One run-level market snapshot

Split picker preparation into three phases:

1. Build the EDGAR company universe once.
2. Run each preset's fundamental tests and determine its own price pool.
3. Fetch quotes and histories once for the union of those pools, then apply each preset's price tests separately.

This preserves each preset's ranking and price limit while removing overlapping Yahoo calls. Reuse the fundamental snapshot for the health screen and deduplicate prospect checks at run level.

A run-scoped company snapshot also feeds fundamentals, discounted-cash-flow inputs, intrinsic price, prospects, and cards. Live prices keep a short freshness lifetime; profile and statement data can be shared consistently throughout the run.

### Card-seeded deep packs

Add a card-seed path to `deep_prep.py`:

- reuse complete, current common card files
- fetch only deep-only filing Items, diffs, forensic checks, extra releases, and extra red-flag terms
- regenerate the deep manifest and index
- include Item 1 in the card pack so quick and deep reads do not fetch it twice
- pass the quick card and notes into the case as dated evidence inputs

Deep roles revalidate high-stakes or stale claims. Quick-reader scores are not valuation evidence.

### Canonical industry updates

Keep the existing shared scanner output. Add one canonical, dated evidence artifact per run and industry for market size, competitors, pricing and costs, regulation, and structural threats.

One update role refreshes that artifact. Each finalist's Industry role then covers only company news, company-versus-peer positioning, and contradictory evidence. The coordinator merges accepted updates back into the canonical artifact, avoiding concurrent agent writes.

### Search on exception

Start forensic accounting, segment economics, model reconciliation, and red-team review with a zero-search allowance. Management claims also starts from local releases and filings.

Quick reads use the pack and canonical industry evidence first. Their default becomes zero searches when those sources answer the question.

Reserve general searches for an unresolved external belief that can materially change the model. Record the belief identifier, why local evidence is insufficient, the query, and whether the result changed the ledger or model. Direct primary-source fetches are measured separately rather than presented as zero network activity.

Difficult cases can escalate. The goal is not a universal low cap; it is to stop routine searches that do not affect a belief or value.

### Persistent research store

Use a manifest-based store under the existing plugin data directory. Manifests record symbol, source accessions, content hashes, parser/code version, source dates, fetch time, freshness class, and missing parts.

Freshness rules:

- Accession-addressed filing and exhibit bodies are immutable and reusable indefinitely.
- Derived Item, search, and diff outputs are keyed by document hash and parser version.
- Submissions, company facts, current frames, prices, analyst estimates, and news refresh on their own schedules.
- Industry claims have claim-level freshness. Structural history lasts longer than current valuation, flows, or competitor figures.
- Corporate actions, changed segment definitions, or changed filing structure force broader invalidation.

Persist quick evidence, deep research, threads, industry artifacts, models, and ledgers. Later deep runs target changed or contradicted beliefs rather than automatically repeating every role. Reuse dated evidence, not stale conclusions.

## 5. Frequent incremental runs

Add a refresh mode that separates cheap updates from research triggers.

Every refresh may update prices, screens, filing indexes, releases, and news. It then identifies new or materially changed candidates and beliefs.

Price-only changes rerun model returns and gate arithmetic without agents. Research is triggered by a new relevant filing, contradicted high-stakes evidence, a corporate action, a changed segment structure, or stale evidence needed by the current question.

A refresh reports what is new, changed, reused, and invalidated. Scheduling remains a separate user decision.

## Delivery phases

### Phase 1 — Correctness and auditability

Implement scenario validation, explicit central identity, shared scenario selection, model/output consistency checks, selection records, and matching page ranking. Add adversarial and label-flip tests.

### Phase 2 — Evaluation foundation

Add point-in-time fact selection, tie-correct statistics, multi-period comparison, frozen-pack replay, and the separate forward outcome store. Establish current-mode baselines before changing selection behavior.

### Phase 3 — Mechanical efficiency

Add the run-level market snapshot, card-seeded deep packs, shared per-symbol Yahoo inputs, and canonical industry updates. Measure actual search and runtime reductions on frozen packs.

### Phase 4 — Calibrated selection

Add deterministic evidence joins, override accounting, cross-candidate comparison, selection preflight, and the smaller-shortlist experiment. Promote only a selector that beats the current and deterministic baselines on the preregistered evaluation criteria without weakening hard checks.

### Phase 5 — Persistence and incremental refresh

Add the persistent research manifests, source-specific invalidation, deep resume, and refresh mode. Keep the current full-run path as a fallback.

## Acceptance criteria

### Correctness

- Unsupported reference or stress labels cannot change a verdict.
- Every gated finalist has a validated model, matching returns, an explicit central scenario, a final red-team run, and required evidence links.
- Gate, re-check, and watchlist tests name the same best and worst scenarios.
- The displayed candidate order equals the persisted selection order.
- Adding future data cannot change a historical screen or rank.

### Evaluation

- Constant-return rank correlation is undefined, and tied fixtures match a tie-aware reference implementation.
- Every compared historical selector uses the same eligible universe and lag-safe facts.
- Every finalist, including failures, has a forward evaluation record.
- Rejected controls are selected by a predetermined rule, not after seeing outcomes.

### Research quality and efficiency

- Frozen replays show no loss of dated high-stakes evidence or required role coverage.
- No finalist deep pack refetches a complete, current common card source.
- Overlapping screen pools share one market snapshot.
- Routine local roles run without general web searches; every exceptional search names the unresolved belief it addresses.
- The engineering target is at least a 50% reduction in general searches on comparable frozen runs, with tens rather than 127 searches for a typical three-finalist run. This is a target to validate, not a promised result or an accuracy claim.

### Selection

- No finalist fails an already-available hard leverage, card-validity, or data-agreement rule.
- The calibrated selector is compared with both the current coordinator and the deterministic baseline on held-out frozen cases and lag-safe mechanical evaluations.
- Forward forecast-error, gate-discrimination, and rejected-control reports begin accumulating before any claim of improved investment accuracy.

## Rollout

- Add the new selector and research behavior behind configuration-controlled modes, with current behavior as the default during evaluation.
- Promote correctness fixes independently; they do not wait for investment-performance evidence.
- Promote efficiency changes after frozen replay shows equivalent evidence coverage and lower actual cost.
- Promote selection changes only after the evaluation criteria are met on data not used to tune the selector.
- Keep full-run fallback and clear invalidation flags for corporate actions, missing sources, and uncertain historical coverage.
- Update the skill documents, role briefs, script contracts, samples, and user-facing run sizes only after measured plans replace the current budgets.

## Calls left to the builder

- Exact manifest layout, locking, retention, and per-source freshness intervals
- The smallest compatibility changes needed for explicit central identity and structured risk identifiers
- Numeric tolerances for model/output agreement and card/data agreement, based on existing engine precision
- Exact frozen-case and walk-forward fixtures
- The preregistered selection metrics and promotion threshold after the current-mode baseline is measured
- Whether a smaller quick-read pool preserves recall, and its eventual size
- Whether a vendor is needed later for delisted history or transcripts

These are implementation choices or measurement-dependent decisions. They do not change the chosen direction.

# Deep research optimization, Phase 3: mechanical efficiency

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Stop paying twice for the same evidence. One market snapshot serves every screen in a run, a deep pack starts from the quick reader's card instead of refetching it, immutable filings are cached by accession rather than for a day, one dated industry artifact per run replaces per-finalist restatement of it, and research roles start from what is already on disk instead of searching.

**Architecture:** A new `lib/second_opinion/snapshot.py` is a small file-backed store of quotes and price histories that `screen.py` reads and writes, so `pick_prep.py` runs its presets against one fetch of the union of their pools. `lib/second_opinion/research_store.py` is the same idea for filings, keyed by accession, so a body is fetched once ever. `deep_prep.py` gains a `--card` seed path that copies the card pack's common files and fetches only what a deep valuation needs beyond them. A canonical industry artifact is merged by one function per run and industry. The research briefs and the budget stop asking for searches that the pack already answers.

**Tech Stack:** Python 3 standard library, the existing package, pytest with every source injected.

**Spec:** `docs/superpowers/specs/2026-12-09-deep-research-optimization-design.md` (§4 Research reuse and search on exception).

## Global Constraints

- Every fetch path stays the existing one (`edgar.frame`, `edgar.submissions`, `edgar.company_facts`, `filing.py`, Yahoo through `market`); this phase adds stores, not sources.
- A cache never hides a missing or partial source: a store miss falls through to the fetch, and a store hit whose manifest says a part is missing reports it as missing.
- Tests inject the fetcher and count calls; nothing hits the network.
- Scripts keep the repository's contract (JSON on stdout, exit 2 with `{"error"}`, docstring, `__main__`, executable).
- Personal identifiers stay out of requests, URLs, fixtures and documents.
- Live prices get a short freshness life (the run); profile and statement bodies are shared for the run; accession-addressed filing bodies are immutable and reusable indefinitely.
- The picker's behaviour does not change: same screens, same pools, same price tests, same finalists on the same inputs. Only the number of fetches moves.
- End every commit message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.

## Review Focus

| Input or condition | Expected behaviour | Test in |
|---|---|---|
| Two presets whose price pools overlap | Yahoo is asked once for a ticker, not twice | Task 1 |
| A snapshot from an earlier run (stale prices) | It is not used: prices are re-fetched, and the run says so | Task 1 |
| A deep pack seeded from a card whose pack is incomplete | The missing part is fetched, not treated as present | Task 2 |
| The same filing body requested a day later | Served from the store, byte-identical, with no network call | Task 3 |
| An industry updated by two finalists | One canonical artifact holds both updates, without a lost write | Task 4 |

---

### Task 1: One market snapshot per run

**Files:**
- Create: `lib/second_opinion/snapshot.py`
- Create: `tests/test_snapshot.py`
- Modify: `skills/stock-screener/scripts/screen.py` (`main`, `run` wiring), `skills/stock-screener/scripts/pick_prep.py` (`_screen` args)

**Interfaces:**
- Produces:
  ```python
  PRICE_TTL_HOURS = 12
  def load(path: Path) -> dict          # {"as_of", "quotes": {SYM: quote}, "history": {SYM: [bars]}}
  def save(path: Path, data: dict) -> Path
  def fresh(data: dict, today: date) -> bool
  def quote_from(data: dict, fetch) -> Callable[[str], dict | None]        # records a miss
  def signals_from(data: dict, fetch) -> Callable[[list[str], date], dict]  # records a miss
  ```
- `screen.py` gains `--snapshot FILE` (read and write back) and passes the wrappers into `run`.
- `pick_prep.py` passes `--snapshot DIR/screen/prices.json` to every screen it runs.

- [ ] **Step 1: Write the failing tests** — `quote_from`/`signals_from` call the fallback once per ticker and serve from the store afterwards; a snapshot older than `PRICE_TTL_HOURS` is not fresh; `screen.run` with a shared snapshot calls the injected fetchers once across two presets.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement `snapshot.py`**, the `--snapshot` flag, and the `pick_prep` flag. Keep `screen.run`'s existing defaults intact: without `--snapshot` nothing changes.
- [ ] **Step 4: Run `tests/test_snapshot.py` and the screen/pick_prep suites.**
- [ ] **Step 5: Commit.**

---

### Task 2: A deep pack seeded from the card

**Files:**
- Modify: `skills/valuation/scripts/deep_prep.py` (a `--card DIR` seed path)
- Modify: `skills/stock-screener/scripts/cards.py` (add Item 1 to the card pack)
- Test: `tests/test_scripts_deep_prep.py`

**Interfaces:**
- Consumes: `cards/<TICKER>/` (the card pack) and `cards/<TICKER>.json` (the scored card) and `.md` (its notes).
- Produces: `deep_prep.py SYMBOL --case DIR [--card CARDS/<TICKER>]` — the pack's common files (financials, quick value, inputs, sentiment, earlier releases) are copied when complete and current; the deep-only work (10-K Items beyond Item 1, diffs, forensic checks, extra releases, extra red-flag terms) is fetched; `INDEX.md` marks every copied file as seeded from the card; the scored card and its notes land in the case as dated evidence the case roles read.

- [ ] **Step 1: Write the failing tests** — a seeded pack reuses the card's `edgar.json` (no second fetch), still builds the deep-only Items, marks each copied file in `INDEX.md`, and copies the card + notes; a card pack missing `edgar.json` fetches it rather than claiming it.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement the seed path** and the Item 1 addition in `cards.py`'s pack plan.
- [ ] **Step 4: Run the deep-prep tests.**
- [ ] **Step 5: Commit.**

---

### Task 3: An accession-addressed research store

**Files:**
- Create: `lib/second_opinion/research_store.py`
- Create: `tests/test_research_store.py`
- Modify: `lib/second_opinion/edgar.py` (`_cached_bytes` for accession-addressed bodies)

**Interfaces:**
- Produces: a store under `<data dir>/research/` with `put(kind, key, body, meta)` / `get(kind, key)` / `manifest()`; freshness classes — `"immutable"` (an accession's body), `"run"` (a quote, a profile) and `"schedule"` (submissions, frames, facts). Immutable entries never expire; `"run"` entries expire with `PRICE_TTL_HOURS` (Task 1's constant); `"schedule"` entries carry their own TTL. A manifest records symbol, accession, content hash, parser version, source date, fetch time, freshness class and missing parts.

- [ ] **Step 1: Write the failing tests** — an immutable body survives a later read with no fetch and comes back byte-identical; a `"run"` entry expires; a manifest reports a missing part rather than implying completeness; a hash mismatch on read is a miss, not a silent hit.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement the store**, and route `edgar._cached_bytes` for accession paths through it so a filing body is fetched once ever.
- [ ] **Step 4: Run the store tests and `tests/test_edgar.py`.**
- [ ] **Step 5: Commit.**

---

### Task 4: One canonical industry artifact per run

**Files:**
- Create: `lib/second_opinion/industry.py`
- Create: `tests/test_industry.py`
- Modify: `skills/stock-screener/scripts/pick_prep.py` (write one artifact per scanned industry) and the industry scanner's brief in `skills/stock-screener/references/picker-roles.md`

**Interfaces:**
- Produces: `merge(existing: dict, update: dict) -> dict` — one dated artifact per industry (`{"industry", "as_of", "claims": [{"topic", "claim", "source", "date", "added_by"}], "updated": [...]}`) with topics for market size, competitors, pricing and costs, regulation and structural threats; a claim is added once (by content), and an update never drops a claim it did not touch. `pick_prep.py` writes `industries/canonical-<n>.json` beside the scanner's own file.
- The scanner's brief says it writes the canonical artifact's claims, and a finalist's Industry role covers only company news, company-versus-peer positioning and contradictory evidence.

- [ ] **Step 1: Write the failing tests** — merging two updates keeps both claims and dates each; the same claim twice appears once; an empty update leaves the artifact unchanged; a malformed artifact raises rather than overwriting.
- [ ] **Step 2: Run them to watch them fail.**
- [ ] **Step 3: Implement `industry.py`** and the `pick_prep` write; update the reference brief.
- [ ] **Step 4: Run the tests and `tests/test_scripts_pick_prep.py`.**
- [ ] **Step 5: Commit.**

---

### Task 5: Search on exception

**Files:**
- Modify: `skills/valuation/references/deep-roles.md` (Shared rules: the search section and the caps)
- Modify: `skills/stock-screener/references/picker-roles.md` (Quick reader: zero searches by default)
- Modify: `skills/stock-screener/SKILL.md` and `skills/valuation/SKILL.md` (the budget paragraphs)
- Test: `tests/test_skills_structure.py` (a new assertion the briefs carry the rule)

**Interfaces:** none — this task changes what the prompts ask for and the default caps.

- [ ] **Step 1: Write the failing test** — the role briefs contain the zero-search default, the exception rule (name the unresolved belief, why local evidence is insufficient, the query, and whether the result changed the ledger or model), and the sentence that a direct primary-source fetch is not a search but is still measured.
- [ ] **Step 2: Run it to watch it fail.**
- [ ] **Step 3: Rewrite the search sections**: forensic, segments, model reconciliation, red team and management claims start at zero; the quick reader starts at zero and searches only for an unresolved external belief; a difficult case may escalate, and the exception is recorded with the belief it addressed.
- [ ] **Step 4: Run the structure tests and the deep-role checks.**
- [ ] **Step 5: Commit.**

---

### Task 6: Documents and version

**Files:** `skills/stock-screener/SKILL.md` (run-folder table: `screen/prices.json`, `industries/canonical-*`), `docs/scripts.md`, `docs/deep-research.md`, `CHANGELOG.md`, both manifests and `tests/test_version.py` (1.21.0).

- [ ] **Step 1: Document** the snapshot, the seeded pack, the research store, the canonical artifact and the search rule where each is used; state the measured effect only as what the code changes (one fetch per ticker per run, one per filing forever).
- [ ] **Step 2: Bump to 1.21.0** and write the changelog.
- [ ] **Step 3: Verify**: `python -m pytest tests -q`, lint the changed files.
- [ ] **Step 4: Commit.**

---

## Self-review notes

- **Coverage of the spec's §4.** One run-level market snapshot → Task 1. Card-seeded deep packs → Task 2. Persistent store → Task 3. Canonical industry updates → Task 4. Search on exception → Task 5. The spec's "run-scoped company snapshot also feeds fundamentals, DCF inputs, intrinsic price, prospects, and cards" is partly covered: the quotes and histories are shared, while the statement and profile fetches already share EDGAR's own frame cache (one fetch per frame per day) — Task 3's `"schedule"` class is where that becomes explicit rather than incidental.
- **Measured, not promised.** The plan asks for call counts in tests, not for a headline percentage: the spec's "at least 50% fewer general searches" is a target that the frozen replay (Phase 2, Task 5) has to show, and this plan does not claim it.
- **Unchanged on purpose:** every preset and criterion, the picker's flow, the gate, and the finalist count.

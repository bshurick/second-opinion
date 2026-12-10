# Deep research optimization, Phase 1: correctness and auditability

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every deep-pick verdict reproducible from saved inputs and rules: one shared definition of each scenario's role, supported-only scenario labels, an explicit central scenario, a model-version digest, a persisted selection record, and a page whose order is that record's order.

**Architecture:** A new pure module `lib/second_opinion/scenarios.py` becomes the single definition of central, gated, stress and reference scenarios for `gate.py`, `track_math.py` and `picks.py`. `model.py` gains the explicit `central` identity, structured `risk_ids` and an `input_digest` that `returns.py` and `deep_run.py` carry through. A new `pick_select.py` writes `selection.json` between the quick reads and the deep valuations; `pick_assemble.py` refuses to assemble anything the record does not support and re-runs the model from `model.json` before gating; `render_pick.py` renders candidates in the record's order.

**Tech Stack:** Python 3 standard library (the arithmetic scripts stay import-free of the package), the existing `second_opinion` package under `lib/`, pytest, and the repo's script contract (shebang, docstring, `main`, executable bit, `exit 2` with `{"error"}`).

**Spec:** `docs/superpowers/specs/2026-12-09-deep-research-optimization-design.md`

## Scope of this plan

The spec is five delivery phases. **This plan implements Phase 1 only** — its "Correctness and auditability" delivery phase, plus the parts of the spec's acceptance criteria that Phase 1's code makes testable. Phases 2–5 each need their own plan, in this order:

- **Phase 2 (evaluation foundation)** starts with the two "Evidence and completion" bullets this plan leaves alone — linking scenario conditions and driver overrides to dated ledger entry ids, and requiring dated support for every growth best-case condition — because they change the `must_be_true` contract that the ledger and `render_deep.py` share, and Phase 2's frozen-pack replay is what shows they hold.
- **Phase 3 (mechanical efficiency)**, **Phase 4 (calibrated selection)** and **Phase 5 (persistence and incremental refresh)** follow their spec sections unchanged.

Nothing here changes the hurdle, the floor, the growth multiple, the search budgets, the re-check path's comparison set, or the research roles.

## Global Constraints

Copied from the spec's Constraints and acceptance criteria; every task includes them.

- SEC data continues through the existing fundamental-research scripts and the EDGAR library.
- Personal identifiers stay out of research requests, URLs, fixtures and documents.
- Tests use frozen data and no live network.
- Production scripts keep the repository's JSON output, error-code and test conventions (`docs/scripts.md`): one JSON object on stdout, `exit 2` with `{"error"}`, a docstring that starts with `Usage:` or describes stdin, a `__main__` guard, and the executable bit.
- Compliance language and the no-buy/sell/hold rule are unchanged.
- Current picker behaviour stays available behind a fallback: `--label-policy legacy` on `pick_assemble.py`, which passes `"label_policy": "legacy"` into `gate.py`. The default is `strict`.
- A cache never hides a missing or partial source — so a validation that cannot be completed is an error, never a warning.
- Numeric tolerances (this plan's builder decisions, taken from the engine's own precision): model value per share `0.01` (`model.py` rounds to 2 decimals), annual return `1e-6` (`returns.py` rounds to 6), price agreement `1%` (`gate.py`'s `PRICE_TOLERANCE`), card-versus-data quick value `max(0.01, 1% of the data value)`, card version = `sha256:<hex>` of the card file's bytes.
- `central` absent means the first scenario, so every `model.json` written before this plan still runs.
- End every commit message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.
- Lint and test commands: `python -m pytest tests -q`, `ruff check lib skills/*/scripts tests`.

## Review Focus

Failure modes the spec implies, no task's happy-path test exercises, and the behaviour a reasonable person expects. Each gets a test in the task named.

| Input or condition | Expected behaviour | Test in |
|---|---|---|
| A saved model with no `central` and a hand-set `reference` reaching the gate | The label is ignored and named in `unsupported_labels`; the verdict is judged, not errored | Task 2 |
| `model.json` edited after the last `deep_run.py` | Assembly stops and names the model that no longer matches its outputs | Task 8 |
| A card re-scored after `selection.json` was written | Assembly stops; the page never shows an order that differs from the record | Task 7 |
| A finalist included by the selection whose deep valuation never finished | Assembly names it as included-but-unvalued instead of dropping it silently | Task 7 |
| A price score raised above its deterministic hint with no dated reason | `pick_select.py` exits 2 naming the ticker | Task 6 |

---

### Task 1: `scenarios.py`, one definition of each scenario's role

**Files:**
- Create: `lib/second_opinion/scenarios.py`
- Create: `tests/test_scenarios_roles.py`
- Modify: `skills/stock-screener/scripts/gate.py:162-215`
- Modify: `skills/stock-screener/scripts/track_math.py:265-306, 353-358, 504-508`
- Modify: `skills/stock-screener/scripts/picks.py:222-230`

**Interfaces:**
- Consumes: nothing.
- Produces:
  ```python
  PRICE_TOLERANCE = 0.01
  def split(model: dict, price: float | None = None, strict: bool = True) -> dict
  def best(rows: list[dict], key: str = "value_per_share") -> dict | None
  def worst(rows: list[dict], key: str = "value_per_share") -> dict | None
  ```
  `split` returns `{"central": <scenario>, "gated": [<scenario>], "supported": [<scenario>], "stress": <scenario>|None, "reference": [<scenario>], "unsupported": [{"name", "label", "why"}]}`. `gated` is every scenario except the stress test and the references, in model order, always including the central one. `supported` is every scenario except the references (this is the re-check's comparison set, unchanged). `best`/`worst` return `None` when no row has a finite number under `key`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scenarios_roles.py
from second_opinion import scenarios


def model(*rows, central=None, price=50.0):
    out = {"price": price, "scenarios": [{"name": n, **kw} for n, kw in rows]}
    if central:
        out["central"] = central
    return out


def test_central_defaults_to_the_first_scenario():
    m = model(("Base", {"value_per_share": 60.0}), ("Bear", {"value_per_share": 40.0}))
    roles = scenarios.split(m)
    assert roles["central"]["name"] == "Base"
    assert [s["name"] for s in roles["gated"]] == ["Base", "Bear"]


def test_a_declared_central_is_the_central_wherever_it_sits():
    m = model(("Bull", {"value_per_share": 90.0}), ("Base", {"value_per_share": 60.0}), central="Base")
    assert scenarios.split(m)["central"]["name"] == "Base"


def test_the_stress_test_is_supported_but_not_gated():
    m = model(("Base", {"value_per_share": 60.0}), ("Bear", {"value_per_share": 40.0}),
              ("Storm", {"value_per_share": 20.0, "stress": True, "risk_ids": ["rate", "credit"]}))
    roles = scenarios.split(m)
    assert roles["stress"]["name"] == "Storm"
    assert [s["name"] for s in roles["gated"]] == ["Base", "Bear"]
    assert [s["name"] for s in roles["supported"]] == ["Base", "Bear", "Storm"]
    assert roles["unsupported"] == []


def test_a_price_implied_reference_is_left_out_entirely():
    m = model(("Base", {"value_per_share": 60.0}), ("Price implies", {"value_per_share": 50.3, "reference": True}))
    roles = scenarios.split(m)
    assert [s["name"] for s in roles["reference"]] == ["Price implies"]
    assert [s["name"] for s in roles["gated"]] == ["Base"]
    assert [s["name"] for s in roles["supported"]] == ["Base"]
    assert roles["unsupported"] == []


def test_best_and_worst_ignore_missing_numbers():
    rows = [{"name": "A", "irr": 0.1}, {"name": "B", "irr": None}, {"name": "C", "irr": 0.03}]
    assert scenarios.worst(rows, "irr")["name"] == "C"
    assert scenarios.best(rows, "irr")["name"] == "A"
    assert scenarios.best([{"name": "B", "irr": None}], "irr") is None


def test_worst_is_by_value_not_by_return_when_asked_for_value():
    rows = [{"name": "A", "value_per_share": 60.0, "irr": 0.04}, {"name": "B", "value_per_share": 40.0, "irr": 0.30}]
    assert scenarios.worst(rows, "value_per_share")["name"] == "B"
    assert scenarios.worst(rows, "irr")["name"] == "A"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_scenarios_roles.py -q`
Expected: FAIL, `ModuleNotFoundError: No module named 'second_opinion.scenarios'`

- [ ] **Step 3: Write `scenarios.py`**

Pure functions, no I/O, no printing. `split` raises `ValueError("the model has no scenarios")` when `model["scenarios"]` is not a non-empty list. The central index is the declared name when `model.get("central")` names a scenario, else `0`. Iterate the remaining scenarios in model order; for each, a `stress` or `reference` label is *supported* — and so honoured — when `strict` is false, or when `strict` is true and the label carries its evidence: `stress` needs `len({str(x) for x in scenario.get("risk_ids") or []}) >= 2`; `reference` needs a finite `value_per_share` and `abs(value / price - 1) <= PRICE_TOLERANCE` against `price` (defaulting to `model.get("price")`). An unsupported label appends `{"name", "label", "why"}` to `unsupported` and the scenario joins `gated`. The `why` strings are fixed, because tests and page notes read them: for `reference`, `"value 40.00 against a price of 50.00 is not what the price implies"` (both `:.2f`, or `"there is no price to check it against"` when either is missing); for `stress`, `"risk_ids names one risk; the compound test needs two"`, or `"no risk_ids"` when the list is empty.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scenarios_roles.py -q`
Expected: PASS

- [ ] **Step 5: Route `gate.py` through `split`**

Add `sys.path.insert(0, str(_HERE.parents[2] / "lib"))` and `from second_opinion import scenarios`. Replace the `_stress`/`_reference` flags built in `run_gate` with `roles = scenarios.split(f["model"], price=price, strict=policy == "strict")`: `stress` is `roles["stress"]` cleaned, `reference` is `roles["reference"]` cleaned, and `rows` are the gated scenarios in model order with their `irr` matched by name. `central` is the row whose name is `roles["central"]["name"]`, not `rows[0]`; pass it into `_growth_result` as a parameter. `worst` is `scenarios.worst(known, "irr")` and `best` is `scenarios.best(known, "irr")`. Add `"unsupported_labels": roles["unsupported"]` to each result (an empty list when none). Read `policy` from `params.get("label_policy", "strict")` and raise `ValueError("label_policy must be strict or legacy")` otherwise.

- [ ] **Step 6: Run the gate tests**

Run: `python -m pytest tests/test_scripts_stock_picker.py -q`
Expected: PASS except the two reference fixtures the next task rewrites; `test_value_reference_scenario_is_not_gated` and `test_growth_reference_scenario_is_never_best` are expected to FAIL here, because their reference values (20 against a price of 50, 400 against 100) are not price-implied.

- [ ] **Step 7: Route `track_math.py` through `split`**

`price_levels(model, style, min_upside)` and `run_deep` use `scenarios.split(model)` (strict). `price_levels` takes `central` from `roles["central"]`, `worst` = `scenarios.worst(roles["gated"])["value_per_share"]`, `best` = `scenarios.best(roles["gated"])["value_per_share"]` (the stress test no longer counts as either). `run_deep`'s comparison set stays `roles["supported"]`, which is the set `supported()` returned. Delete `supported()` and its import sites. `track_math` needs its own `sys.path.insert(0, str(_HERE.parents[2] / "lib"))`.

- [ ] **Step 8: Run the track-math tests and update the two that encode the old worst/best**

Run: `python -m pytest tests/test_scripts_track_math.py -q`
Expected: FAIL where a fixture's stress test was the lowest or highest value. In `test_growth_best_and_upside_exclude_the_stress_test`, the assertion holds as written; a value-style fixture whose stress value is the lowest must now report the worst *gated* value — update that assertion and say so in a comment.

- [ ] **Step 9: Route `picks.worst_case` through `split`**

`worst_case(baseline)` returns `(scenarios.worst(roles["gated"])["value_per_share"], roles["central"]["value_per_share"])`, or `None` when either is not a finite number.

- [ ] **Step 10: Run the picks tests**

Run: `python -m pytest tests/test_scripts_picks.py -q`
Expected: PASS. `test_worst_case_leaves_out_stress_and_reference_scenarios` keeps its meaning; extend it with a stress value *below* the worst and a reference value *above* the best, and assert both are excluded.

- [ ] **Step 11: Lint and commit**

```bash
ruff check lib skills/stock-screener/scripts tests
git add lib/second_opinion/scenarios.py tests/test_scenarios_roles.py skills/stock-screener/scripts/gate.py skills/stock-screener/scripts/track_math.py skills/stock-screener/scripts/picks.py tests/test_scripts_track_math.py tests/test_scripts_picks.py
git commit -m "Deep picker: one definition of each scenario's role, shared by the gate, the re-check and the watchlist"
```

---

### Task 2: A scenario label is honoured only when its evidence is there

**Files:**
- Modify: `lib/second_opinion/scenarios.py` (already does the work; this task adds the contract behind it)
- Modify: `skills/valuation/scripts/model.py:43-51, 483-500`
- Modify: `tests/test_scripts_valuation_deep.py` (the `stress` fixtures)
- Modify: `tests/test_scripts_deep_run.py` (its `scen()` helper)
- Modify: `tests/test_scripts_stock_picker.py` (the gate fixtures and the two reference tests)
- Test: `tests/test_scripts_stock_picker.py`

**Interfaces:**
- Consumes: `scenarios.split`, `scenarios.best`, `scenarios.worst`.
- Produces: `model.py` accepts and validates `"central"`, per-scenario `"risk_ids"` and echoes both; `gate.py` reads `"label_policy"` and reports `"unsupported_labels"` on each result.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scripts_stock_picker.py — appended
def test_an_unsupported_reference_label_cannot_change_a_verdict(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])
    plain = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    labelled = copy.deepcopy(f)
    labelled["model"]["scenarios"][1]["reference"] = True
    got = run_stdin(GATE, {"finalists": [labelled]}, capsys, monkeypatch)["results"][0]
    assert plain["verdict"] == got["verdict"] == "fail"
    assert got["unsupported_labels"] == [{"name": "Bear", "label": "reference",
                                          "why": "value 40.00 against a price of 50.00 is not what the price implies"}]


def test_an_unsupported_stress_label_cannot_change_a_verdict(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, 0.03), ("Storm", 10, -0.5)])
    plain = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    labelled = copy.deepcopy(f)
    labelled["model"]["scenarios"][2].update({"stress": True, "risk_ids": ["rate"]})
    got = run_stdin(GATE, {"finalists": [labelled]}, capsys, monkeypatch)["results"][0]
    assert plain["verdict"] == got["verdict"] == "fail"
    assert plain["worst"]["name"] == got["worst"]["name"] == "Storm"
    assert got["stress"] is None and got["unsupported_labels"][0]["label"] == "stress"


def test_a_stress_label_with_two_risk_ids_is_honoured(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, 0.03), ("Storm", 10, -0.5)])
    f["model"]["scenarios"][2].update({"stress": True, "risk_ids": ["rate", "credit"]})
    got = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    assert got["verdict"] == "pass_flagged" and got["stress"]["name"] == "Storm"
    assert got["unsupported_labels"] == [] and got["worst"]["name"] == "Bear"


def test_legacy_label_policy_keeps_the_old_reading_of_labels(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])
    f["model"]["scenarios"][1]["reference"] = True
    got = run_stdin(GATE, {"label_policy": "legacy", "finalists": [f]}, capsys, monkeypatch)["results"][0]
    assert got["verdict"] == "pass_flagged" and got["unsupported_labels"] == []
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest tests/test_scripts_stock_picker.py -q -k "label or risk_ids"`
Expected: FAIL — `unsupported_labels` is missing from the output.

- [ ] **Step 3: Add the `risk_ids` contract to `model.py`**

Validate, in `run_model`, before valuing: `risk_ids`, when present, is a list of distinct non-empty strings (`"risk_ids must be a list of distinct non-empty strings"`); a scenario with `stress` needs at least two (`"the stress test needs risk_ids naming at least two distinct risks; 'Storm' names 1"`); a scenario that is neither the stress test nor a reference carries at most one (`"'Bear' names 2 risks, so it is the compound case; mark it stress or leave one risk"`). Echo `risk_ids` on each output scenario (empty list when absent) and add `"central": <name>` at the top level.

- [ ] **Step 4: Run the model tests and update their fixtures**

Run: `python -m pytest tests/test_scripts_valuation_deep.py tests/test_scripts_deep_run.py -q`
Expected: FAIL where a fixture marks a scenario `stress` without two `risk_ids`. Give each one `"risk_ids": ["a", "b"]` (distinct words), and add one test to `test_scripts_valuation_deep.py` asserting the three exit-2 messages.

- [ ] **Step 5: Rewrite the two reference fixtures in `test_scripts_stock_picker.py`**

`test_value_reference_scenario_is_not_gated` uses a reference worth the price (value `50`, irr `0.0`) and still asserts `pass`. `test_growth_reference_scenario_is_never_best` uses a reference worth the price (value `100`, a high irr) so the best case is still `Bull`; its `value_range` assertion keeps `[130, 200]`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_stock_picker.py tests/test_scripts_valuation_deep.py tests/test_scripts_deep_run.py -q`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add lib/second_opinion/scenarios.py skills/valuation/scripts/model.py tests/test_scripts_stock_picker.py tests/test_scripts_valuation_deep.py tests/test_scripts_deep_run.py
git commit -m "Deep picker: a reference or stress label counts only when the model supports it, with a legacy fallback"
```

---

### Task 3: The model declares its central scenario

**Files:**
- Modify: `skills/valuation/scripts/model.py` (input parsing and the output dict)
- Modify: `skills/stock-screener/scripts/gate.py` (already reads `scenarios.split`)
- Test: `tests/test_scripts_valuation_deep.py`, `tests/test_scenarios_roles.py`

**Interfaces:**
- Produces: `model.py` accepts top-level `"central": "<scenario name>"`, rejects a name that is missing, the stress test or a reference, and emits `"central": "<name>"` with the named scenario moved to position 0 of `scenarios` and `returns_input.scenarios`. Absent `central` keeps the first scenario central.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_central_scenario_is_declared_and_moved_first() -> None:
    m = run_model({"shares_outstanding": 1, "base_discount_rate": 0.09, "price": 50, "central": "Steady",
                   "segments": [{"name": "Core", "kind": "asset", "value": 55}],
                   "scenarios": [{"name": "Boom", "overrides": {}}, {"name": "Steady", "overrides": {}}]})
    assert m["central"] == "Steady" and [s["name"] for s in m["scenarios"]] == ["Steady", "Boom"]
    assert [s["name"] for s in m["returns_input"]["scenarios"]] == ["Steady", "Boom"]


@pytest.mark.parametrize("central, needle", [
    ("Nope", "central must name a scenario"),
    ("Storm", "the central scenario cannot be the stress test"),
    ("Implied", "the central scenario cannot be a reference scenario"),
])
def test_a_bad_central_identity_is_exit_2(central, needle) -> None:
    ...  # scenarios Steady, Storm (stress, two risk_ids), Implied (reference)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_scripts_valuation_deep.py -q -k central`
Expected: FAIL — `central` is not in the output.

- [ ] **Step 3: Implement the identity in `model.py`**

After the existing scenario validation, resolve `central` (`params.get("central")`, default the first scenario's name), raise the three messages above, and after `results` is built move the central one to index 0 (`[central] + [s for s in results if s is not central]`, keeping relative order). Add `"central": central_name` to the returned dict. `_implied` already gets `results[0]["name"]`, which is now the central one; say so in its docstring.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_valuation_deep.py tests/test_scripts_deep_run.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/valuation/scripts/model.py tests/test_scripts_valuation_deep.py
git commit -m "Valuation model: the central scenario is named in the model, not implied by position"
```

---

### Task 4: One digest ties `model.json` to its outputs and its runs

**Files:**
- Modify: `skills/valuation/scripts/model.py` (add `_digest`, emit `input_digest`, put `model_digest` in `returns_input`)
- Modify: `skills/valuation/scripts/returns.py:68-90, 122-128`
- Modify: `skills/valuation/scripts/deep_run.py:156-196`
- Test: `tests/test_scripts_valuation_deep.py`, `tests/test_scripts_deep_run.py`

**Interfaces:**
- Produces: `model.py` emits `"input_digest": "sha256:<hex>"` and `returns_input["model_digest"]`; `returns.py` echoes `"model_digest"`; `deep_run.summarize` adds `"model_digest"` so `runs.json` carries it. The canonical form, in `model.py` and again in `pick_assemble.py` (Task 8): `json.dumps({k: v for k, v in params.items() if not str(k).startswith("_")}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` encoded UTF-8.

- [ ] **Step 1: Write the failing test**

```python
def test_the_model_digest_is_the_same_through_the_returns_and_the_run(tmp_path, capsys) -> None:
    # write model.json, run deep_run.py, then:
    model = json.loads((case / "model.out.json").read_text())
    rets = json.loads((case / "returns.out.json").read_text())
    runs = json.loads((case / "runs.json").read_text())
    assert model["input_digest"].startswith("sha256:")
    assert rets["model_digest"] == model["input_digest"] == runs[-1]["model_digest"]

def test_an_underscore_key_does_not_change_the_digest() -> None:
    # the same params with and without "_notes" give the same input_digest
```

- [ ] **Step 2: Run to verify it fails**

Run: `python -m pytest tests/test_scripts_deep_run.py -q -k digest`
Expected: FAIL — `KeyError: 'input_digest'`

- [ ] **Step 3: Implement the digest**

In `model.py`: `import hashlib`, a `_digest(params)` helper at module level, `"input_digest": _digest(params)` in the result, `"model_digest": _digest(params)` in `returns_input`. In `returns.py`: validate `model_digest` is a string when present and echo it in the result (null when absent). In `deep_run.summarize`: `"model_digest": model.get("input_digest")`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_deep_run.py tests/test_scripts_valuation_deep.py -q`
Expected: PASS. `tests/test_scripts_deep_run.py:56` asserts the exact key set of a run entry; add `model_digest` there.

- [ ] **Step 5: Commit**

```bash
git add skills/valuation/scripts/model.py skills/valuation/scripts/returns.py skills/valuation/scripts/deep_run.py tests/test_scripts_deep_run.py tests/test_scripts_valuation_deep.py
git commit -m "Valuation: a digest of the model input, carried through returns and the run history"
```

---

### Task 5: Case fixtures built by the engine, not by hand

**Files:**
- Create: `tests/case_fixtures.py`
- Modify: `tests/test_scripts_pick_assemble.py:25-45` (`write_case`, `make_run`)

**Interfaces:**
- Produces:
  ```python
  def write_case(cases: Path, symbol: str, scen: list[tuple[str, float]], price: float = 50.0,
                 *, page: bool = True, red_team: bool = True) -> dict  # {"values": {...}, "irrs": {...}}
  ```
  Each `scen` entry is `(name, value_per_share)`; the return per share follows from the model, so no fixture asserts a made-up return.

- [ ] **Step 1: Write the failing test**

```python
def test_a_case_is_built_by_the_engine(tmp_path) -> None:
    write_case(tmp_path, "SAFE", [("Base", 90.0), ("Bear", 40.0)])
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    rets = json.loads((tmp_path / "deep-SAFE" / "returns.out.json").read_text())
    assert [s["value_per_share"] for s in model["scenarios"]] == [90.0, 40.0]
    assert rets["scenarios"][0]["irr"] == pytest.approx((90.0 / 50.0) ** 0.2 - 1, abs=1e-6)
    assert json.loads((tmp_path / "deep-SAFE" / "runs.json").read_text())[-1]["label"] == "red-team"
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q -k built_by_the_engine`
Expected: FAIL — no model.out.json is produced by the current hand-written helper.

- [ ] **Step 3: Write `tests/case_fixtures.py`**

`write_case` writes `model.json`:
```python
{"symbol": symbol, "price": price, "shares_outstanding": 1, "years": 6, "horizon": 5,
 "base_discount_rate": 0.09, "tax_rate": 0.21, "central": scen[0][0],
 "segments": [{"name": "Business", "kind": "asset", "value": 0}],
 "scenarios": [{"name": name, "overrides": {"Business": {"value": value}}} for name, value in scen]}
```
then runs `deep_run.py --case DIR --label baseline` and again with `--label red-team`, through the module's `main` with `capsys`, and returns `{"values": {...}, "irrs": {name: (value / price) ** (1 / 5) - 1}}`. An asset segment gives exactly `value_per_share = value` and no distributions, so the annual return is that closed form. `page=True` writes an empty `page.json`. `make_run` keeps its signature and its `used=` budget behaviour.

- [ ] **Step 4: Move the fixtures to values the gate can judge**

Rewrite `SCEN` at `price=50`, using the closed form: `SAFE` = Base `90.0` (12.5% a year), Bear `52.0` (0.8%); `ABOVE` = Base `95.0` (13.7%), Bear `60.0` (3.7%); `LOSS` = Base `85.0` (11.2%), Bear `45.0` (-2.1%).

Three expectations change with the engine's arithmetic, and each one is the honest verdict rather than a loosened assertion:

- `SAFE` and `ABOVE` are `pass_flagged`, not `pass`: with no distributions, a gated scenario earns at least the floor exactly when its value is at or above the price, so "every scenario above the price" holds by construction. The plain `pass` path stays covered by `test_gate_verdicts_and_order`, which builds finalist dicts directly.
- So `test_three_finalists_make_the_gate_the_pick_and_the_page` asserts `{"SAFE": "pass_flagged", "ABOVE": "pass_flagged", "LOSS": "fail"}` and `{"pass": 0, "pass_flagged": 2, "fail": 1}`; `out["picks"]` and `out["near_misses"]` are unchanged.
- `test_hurdle_floor_cases_and_missing_extras` runs `LOSS` with `--hurdle 0.07 --floor -0.03`: its worst return (-2.1%) clears the -3% floor and its Bear value (45) sits below the price, so it is a plain `pass` — `out["picks"] == ["LOSS"]` and `out["gate"]["pass"] == 1` stand as written.

Every other assertion in the file keeps its meaning; replace a hand-written figure only where it named one of the old invented returns.

- [ ] **Step 5: Run the file**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q`
Expected: PASS (with the assembly checks of Tasks 7 and 8 not yet in place)

- [ ] **Step 6: Commit**

```bash
git add tests/case_fixtures.py tests/test_scripts_pick_assemble.py
git commit -m "Tests: deep-valuation case fixtures built by the engine, so a saved output and its input agree"
```

---

### Task 6: `pick_select.py` writes the selection record

**Files:**
- Create: `skills/stock-screener/scripts/pick_select.py` (executable: `chmod +x`)
- Create: `tests/test_scripts_pick_select.py`
- Modify: `tests/test_scripts_pick_assemble.py` (`make_run` writes a matching `selection.json`, its `.data.json` files gain `quick_value` and `leverage`)

**Interfaces:**
- Produces: `pick_select.py --run DIR [--include SYM,...] [--overrides FILE] [--as-of YYYY-MM-DD]` writes `DIR/selection.json` and prints `{"out", "as_of", "profile", "included", "excluded", "checks", "flags"}`. `selection.json` is `{"version": 1, "as_of", "profile", "policy": {"rank": "coordinator", "mechanical": "price-first", "rubric": "quick-read-v1"}, "candidates": [...], "checks": [...]}`; each candidate is `{"ticker", "name", "industry", "origin", "held", "card_version", "reader", "rubric_version", "hint": {"field", "value"}, "score", "score_delta", "adjusted_return", "evidence": {"supports", "contradicts"}, "eligibility": {"card", "leverage", "data"}, "features": {...}, "mechanical_rank", "rank", "included", "reason"}`; `rank` is 1-based over the `--include` order and `null` when excluded.

- [ ] **Step 1: Write the failing tests**

The file's own `make_run_with_cards(tmp_path, *, industries=None, leverage=None, card_quick_value=None, hints=None)` writes a run folder with four cards — `CHEAP` price score 5, `MID` 3, `DEAR` 2, `OTHER` 3 — their `.data.json` files (`quick_value.base` 60.0, `irr_5y` 0.1, `leverage.ok` true), `pool.json` and `run.json`. `hints` overrides a card's `value_hint`, which defaults to the card's own price score so that no test needs an override it does not mean to test.

```python
def test_the_record_ranks_by_price_first_then_records_the_coordinators_order(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)  # value scores: CHEAP 5, MID 3, DEAR 2, OTHER 3
    rc, out = run_json(select, ["--run", str(run), "--include", "MID,CHEAP"], capsys)
    rec = json.loads((run / "selection.json").read_text())
    assert rc == 0 and rec["version"] == 1
    by = {c["ticker"]: c for c in rec["candidates"]}
    assert by["CHEAP"]["mechanical_rank"] == 1 and by["MID"]["mechanical_rank"] == 2
    assert by["MID"]["rank"] == 1 and by["CHEAP"]["rank"] == 2 and by["DEAR"]["rank"] is None
    assert out["included"] == ["MID", "CHEAP"]


def test_a_score_raised_above_its_hint_needs_a_dated_reason(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"CHEAP": 3})
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "override" in out["error"]
    (run / "selection-in.json").write_text(json.dumps({"overrides": {"CHEAP": {
        "reason": "2026-12-08: the 8-K shows the backlog converting", "adjusted_return": 0.14, "delta": 2}}}))
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 0 and json.loads((run / "selection.json").read_text())["candidates"][0]["adjusted_return"] == 0.14


@pytest.mark.parametrize("include, needle", [
    ("CHEAP,NOPE", "NOPE"), ("CHEAP,CHEAP", "twice"), ("", "include"),
])
def test_bad_include_lists_are_exit_2(include, needle, tmp_path, capsys) -> None: ...


def test_a_levered_name_cannot_be_included(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, leverage={"CHEAP": {"ok": False, "why": "net debt 3.1x EBITDA"}})
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "leverage" in out["error"]


def test_a_card_that_disagrees_with_its_data_file_is_exit_2(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, card_quick_value={"CHEAP": {"fair_value": 99.0, "irr_5y": 0.9}})
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "quick value" in out["error"]


def test_the_composition_rules_are_checked_in_their_conditional_form(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, industries={"A": "Banks", "B": "Banks", "C": "Banks"})
    rc, out = run_json(select, ["--run", str(run), "--include", "A,B,C"], capsys)
    assert rc == 0 and out["checks"][0] == {"rule": "industry-diversity", "status": "fail",
                                            "detail": "3 finalists in Banks; at most 2 from one industry"}
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_scripts_pick_select.py -q`
Expected: FAIL — the script does not exist.

- [ ] **Step 3: Write `pick_select.py`**

Read `cards/<TICKER>.json` (never `*.data.json`), `cards/<TICKER>.data.json`, `pool.json` (for `ticker`, `held`, `themes`, `contrarian`) and `run.json`'s profile (`growth.run_profile`). The price field is `value` in a value run and `upside` in a growth run; `hint` is `value_hint` or `upside_hint`. `score_delta = score - hint` (null when `hint` is null). `card_version` is `"sha256:" + sha256(card file bytes)`. `rubric_version` is `"quick-read-v1"`. `reader` and `contradicts` come from `selection-in.json`, defaulting to `"unrecorded"` and `[]`. `adjusted_return` defaults to the data file's `quick_value.irr_5y` in a value run and `yardstick.growth_for_upside` in a growth run. `eligibility.leverage` is `"ok"`/`"high"`/`"unknown"` from `leverage.ok` (`false`/`true`/`null`); `eligibility.data` is `"ok"` unless the card's `quick_value` (`fair_value`, `irr_5y`) differs from the data file's (`base`, `irr_5y`) beyond `max(0.01, 1% of the data value)`, in which case `"disagree"`; `eligibility.card` is `"invalid"` when a score is outside 1-5 or an evidence item lacks a source or a date. Exit 2 on a missing `selection.json`-less run folder (no cards), an unknown or repeated `--include` name, an included name with leverage `high`, any card with `eligibility.data == "disagree"` or `eligibility.card == "invalid"`, and an override that is missing or whose `delta` does not equal `score - hint` while `score > hint`. `checks` lists industry diversity (`>2` from one industry), theme concentration (`>2` sharing a theme; growth: `>1` from a `crowded` theme read from `context/themes.json`), contrarian (when any pool name has `contrarian`), and — in a growth run — less-watched (when an included name has an `upside` of 3 or more, at least one included name has `analysts.count <= 15` or `market_cap < 20e9`). A failing check is reported, never fatal.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_pick_select.py -q`
Expected: PASS

- [ ] **Step 5: Make `make_run` produce the record and the data the record needs**

In `tests/test_scripts_pick_assemble.py`, give each `.data.json` `quick_value: {"basis": "dcf", "base": 60.0, "irr_5y": 0.1}` and `leverage: {"ok": True}`, and call `pick_select.py` at the end of `make_run` with `--include` = the three finalists so `selection.json` exists. Cards whose score equals their hint (all are `3` against a `3` hint) need no override.

- [ ] **Step 6: Run the file**

Run: `python -m pytest tests/test_scripts_pick_assemble.py tests/test_scripts_pick_select.py -q`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
chmod +x skills/stock-screener/scripts/pick_select.py
git add skills/stock-screener/scripts/pick_select.py tests/test_scripts_pick_select.py tests/test_scripts_pick_assemble.py
git commit -m "Deep picker: pick_select.py records the ranking and every inclusion and exclusion before the deep valuations"
```

---

### Task 7: `pick_assemble.py` assembles only what the selection supports

**Files:**
- Modify: `skills/stock-screener/scripts/pick_assemble.py:150-173, 212-350`
- Test: `tests/test_scripts_pick_assemble.py`

**Interfaces:**
- Consumes: `selection.json` and `card_version`.
- Produces: `pick.json` gains `"selection": <selection.json>`; every gate result and note is unchanged; new exit-2 messages name the ticker and the rule.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_run_without_a_selection_record_is_exit_2(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "selection.json").unlink()
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "selection.json" in out["error"] and not (run / "gate.json").exists()


def test_finalists_must_follow_the_selection_order(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(("LOSS", "SAFE", "ABOVE"))], capsys)
    assert rc == 2 and "selection order" in out["error"] and "LOSS" in out["error"]


def test_an_included_name_without_a_valuation_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    shutil.rmtree(tmp_path / "deep-ABOVE")
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", "SAFE=" + URLS["SAFE"]], capsys)
    assert rc == 2 and "ABOVE" in out["error"] and "selection" in out["error"]


def test_a_card_rescored_after_the_selection_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "SAFE.json").write_text(json.dumps(card("SAFE", scores={"quality": 5, "direction": 3, "tailwind": 4, "value": 3})))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "pick_select.py" in out["error"]


def test_the_record_reaches_the_page_input(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, _ = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    pick = json.loads((run / "pick.json").read_text())
    assert rc == 0 and pick["selection"] == json.loads((run / "selection.json").read_text())
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q -k "selection or rescored or selection_order"`
Expected: FAIL — no selection is read.

- [ ] **Step 3: Implement the selection checks, before the gate**

Read `DIR/selection.json`; exit 2 when it is absent, not a JSON object, `version != 1`, or `candidates` is not a list, with `"the run has no usable selection.json; run pick_select.py --run DIR first"`. Build `rows = {ticker: row}`. Exit 2 when: a finalist has no row or `included` is false (`"X is not among the selection's finalists"`); the `--finalists` order differs from the rows' `rank` order (`"--finalists lists LOSS before SAFE; the selection order is SAFE, LOSS"`); a row is `included` but is not a finalist (`"selection includes ABOVE, which has no deep valuation; rerun pick_select.py without it and say why in notes"`); a finalist's row has `eligibility.leverage == "high"`; a finalist's card on disk hashes to a different `card_version` (`"cards/SAFE.json changed after the selection was recorded; rerun pick_select.py"`); or a finalist's card and `.data.json` disagree on the quick value (reuse the same tolerance rule as `pick_select.py`). Pass `"label_policy": ns.label_policy` into the gate input and add `--label-policy {strict,legacy}` (default `strict`) to the parser.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q`
Expected: PASS

- [ ] **Step 5: Put the record in `pick.json` and surface unsupported labels**

Add `"selection": selection` to `pick`. For each gate result with a non-empty `unsupported_labels`, append a note: `"SYM: the scenario 'Bear' is marked a reference but its value is not the price, so it was judged like any other scenario."`

- [ ] **Step 6: Run the file and commit**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q`

```bash
git add skills/stock-screener/scripts/pick_assemble.py tests/test_scripts_pick_assemble.py
git commit -m "Deep picker: assembly refuses a run the selection record does not support"
```

---

### Task 8: `pick_assemble.py` re-runs the valuation before it gates it

**Files:**
- Modify: `skills/stock-screener/scripts/pick_assemble.py` (`gate_input`, `run`)
- Test: `tests/test_scripts_pick_assemble.py`

**Interfaces:**
- Produces: `pick_assemble.py` reads `deep-SYM/model.json` and `runs.json` as well as the outputs, re-runs `model.py` and `returns.py` from `model.json`, and exits 2 with `{"error"}` naming the first divergence. Tolerances: value `0.01`, return `1e-6`, price `1%`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_model_output_that_does_not_match_its_input_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    model["scenarios"][0]["value_per_share"] = 99.0
    (tmp_path / "deep-SAFE" / "model.out.json").write_text(json.dumps(model))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "model.json" in out["error"]


def test_a_model_edited_after_the_run_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    params = json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())
    params["segments"][0]["value"] = 123.0
    (tmp_path / "deep-SAFE" / "model.json").write_text(json.dumps(params))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "digest" in out["error"].lower()


def test_a_valuation_without_a_red_team_run_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    write_case(tmp_path, "SAFE", [("Base", 90.0), ("Bear", 52.0)], red_team=False)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "red team" in out["error"].lower()


def test_an_unresolved_no_best_case_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    write_case(tmp_path, "SAFE", [("Base", 95.0), ("Bear", 90.0)])  # no scenario beats the central one
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "NO_BEST_CASE" in out["error"]


def test_a_model_without_a_declared_central_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    params = json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())
    params.pop("central")
    (tmp_path / "deep-SAFE" / "model.json").write_text(json.dumps(params))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "central" in out["error"]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q -k "does_not_match or edited_after or red_team or no_best_case or declared_central"`
Expected: FAIL — none of these are checked.

- [ ] **Step 3: Implement the valuation checks**

In `gate_input`, per finalist, after loading the two output files, check in this order — the declared central identity, then the digest, then the rerun — so each error names the first real problem. Require `model.json` and `runs.json` (`"finalist SAFE has no model.json in <case>"`). Require `model.json["central"]` and `model.out.json["central"] == model.out.json["scenarios"][0]["name"]` (`"SAFE: the model does not name its central scenario; set central in model.json and rerun deep_run.py"`). Compute `_digest(model.json's params)` and require it to equal `model.out.json["input_digest"]`, `returns.out.json["model_digest"]` and the last run's `model_digest` (else `"SAFE: model.json has changed since its last run (digest mismatch); run deep_run.py --case <case>"`). Load `model.py` and `returns.py` through the existing `_load` helper, run them on the cleaned `model.json` params, and compare every scenario name and value against `model.out.json` (missing, extra or `abs(diff) > 0.01` → `"SAFE: model.out.json does not match model.json — scenario 'Base' is 99.00 there and 90.00 when rerun; run deep_run.py --case <case>"`), then each `irr` and the price against `returns.out.json` (`1e-6`, `1%`). Require a run whose `label`, lowercased with `-` normalised to a space, starts with `red team` and whose `model_digest` is the current one (`"SAFE: no red-team run of the current model; run deep_run.py --case <case> --label red-team"`), and no `NO_BEST_CASE` flag on the latest run sharing that digest (`"SAFE: NO_BEST_CASE is unresolved — the model has no scenario better than the central one"`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_pick_assemble.py -q`
Expected: PASS

- [ ] **Step 5: Run the whole suite**

Run: `python -m pytest tests -q -ra`
Expected: PASS. Failures in `tests/test_scripts_deep_run.py` or `tests/test_scripts_picks.py` mean a saved-artifact shape changed without its reader; fix the reader, not the test, unless the test asserts the old shape.

- [ ] **Step 6: Commit**

```bash
git add skills/stock-screener/scripts/pick_assemble.py tests/test_scripts_pick_assemble.py
git commit -m "Deep picker: the gate reruns the model from its saved input and refuses a stale or unred-teamed valuation"
```

---

### Task 9: The page's order is the selection record's order

**Files:**
- Modify: `skills/stock-screener/scripts/render_pick.py:93-160` (`SCRIPT`), `176-240` (`_validate`, `build`), the module docstring
- Modify: `docs/samples/stock-picker.json`
- Test: `tests/test_scripts_stock_picker.py`

**Interfaces:**
- Consumes: `data["selection"]` (Task 7 writes it).
- Produces: `build()` returns candidate rows ordered by the record — included rows by `rank`, then excluded rows by `mechanical_rank`, then ticker. `_validate` raises `InvalidInput` when `selection` is missing, its `version` is not 1, a candidate is absent from the record, or an included row is absent from `candidates`.

- [ ] **Step 1: Write the failing tests**

```python
def _render_to(data: dict, out: Path, tmp_path: Path, capsys) -> None:
    src = tmp_path / (out.stem + ".json")
    src.write_text(json.dumps(data))
    run_json(load_script(RENDER), ["--in", str(src), "--out", str(out)], capsys)


def test_the_page_order_is_the_records_order_whatever_the_input_order(tmp_path, capsys) -> None:
    data = pick_input()  # pick_input() gains a "selection" block: SAFE 1, ABOVE 2, LOSS 3 included, OTHER excluded
    shuffled = copy.deepcopy(data)
    shuffled["candidates"] = list(reversed(shuffled["candidates"]))
    _render_to(data, tmp_path / "a.html", tmp_path, capsys)
    _render_to(shuffled, tmp_path / "b.html", tmp_path, capsys)
    assert (tmp_path / "a.html").read_text() == (tmp_path / "b.html").read_text()


def test_a_candidate_missing_from_the_selection_is_exit_2(tmp_path, capsys) -> None:
    data = pick_input()
    data["candidates"].append({"ticker": "GHOST", "scores": {"quality": 3, "direction": 3, "tailwind": 3, "value": 3}})
    rc, out = run_json(load_script(RENDER), ["--in", str(_write(data, tmp_path)), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 2 and "GHOST" in out["error"] and "selection" in out["error"]


def test_a_pick_input_without_a_selection_is_exit_2(tmp_path, capsys) -> None:
    data = pick_input()
    del data["selection"]
    rc, out = run_json(load_script(RENDER), ["--in", str(_write(data, tmp_path)), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 2 and "selection" in out["error"]
```

`_write(data, tmp_path)` is a two-line helper that writes `data` to `tmp_path / "in.json"` and returns the path.

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest tests/test_scripts_stock_picker.py -q -k "order or selection"`
Expected: FAIL — `selection` is not read.

- [ ] **Step 3: Order and validate**

In `build`, order `data["candidates"]` into a new list: included rows by `rank`, then excluded by `mechanical_rank`, then by ticker, using `{row["ticker"]: row}` from `data["selection"]["candidates"]`; pass that list to `page.render`. In `_validate`, require the `selection` block and every join. In `SCRIPT`, delete `.sort((a, b) => b.total - a.total || (b.finalist - a.finalist))` — the server's order is the order — and show `#<rank>` beside a finalist's name plus the record's `reason` in the open row; change the Candidates card's sub text from "highest total first" to "in the order the selection recorded" and say in its help text that the order is the coordinator's, recorded in `selection.json`, not a sum of the scores.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_scripts_stock_picker.py -q`
Expected: PASS

- [ ] **Step 5: Regenerate the sample and the page audit**

Add a `selection` block to `pick_input()` (included `SAFE`, `ABOVE`, `LOSS` ranked 1-3, `OTHER` excluded with a reason) and write it to `docs/samples/stock-picker.json` so `test_render_pick_sample_is_current` passes. Re-run `python -m pytest tests -q -k page` to confirm the headless-Chrome audits still pass.

- [ ] **Step 6: Commit**

```bash
git add skills/stock-screener/scripts/render_pick.py docs/samples/stock-picker.json tests/test_scripts_stock_picker.py
git commit -m "Deep picks page: candidates in the recorded selection order, never a sum of scores"
```

---

### Task 10: Documents, sample and version

**Files:**
- Modify: `skills/stock-screener/SKILL.md` (the deep-picker steps, the run-folder table, the scripts table, the exit-code row)
- Modify: `skills/valuation/SKILL.md:344-352` (scenario step: `central` and `risk_ids`)
- Modify: `docs/scripts.md` (`pick_select.py` row; `pick_assemble.py`, `render_pick.py`, `gate.py`, `model.py` rows)
- Modify: `docs/deep-research.md` (one sentence on the selection record)
- Modify: `CHANGELOG.md`, `.claude-plugin/plugin.json` (version `1.19.0`)

**Interfaces:** none.

- [ ] **Step 1: Update the screener's step 11**

Replace "Rank the cards … with judgement, and choose three to five finalists" with: write `selection-in.json` (overrides with a dated reason, an adjusted return and the score delta) when a price score moved above its hint, then run `pick_select.py --run DIR --include SYM,SYM,SYM`; it writes `selection.json` and prints the composition `checks`. Fold the existing composition bullets into one line pointing at those checks, and add: a failed check is a reason to reconsider, not a block, and the reason for each choice goes in `selection-in.json`'s `reasons`. Add `selection-in.json` (the coordinator) and `selection.json` (`pick_select.py`) to the run-folder table, `pick_select.py` to the scripts table, and `pick_select.py`'s exit 2 cases to the exit-code row. Add one line to step 14: `pick_assemble.py` exits 2 when the finalists are not the selection's finalists, in its order.

- [ ] **Step 2: Update the valuation's scenario step**

In `skills/valuation/SKILL.md` step 6.4: "Set `central` to the name of the central scenario" in place of "The first scenario is the central one"; "Give the stress test `"risk_ids"` naming at least two distinct risks" and "a scenario that is not the stress test names at most one risk" beside the stress sentence.

- [ ] **Step 3: Update `docs/scripts.md` and `docs/deep-research.md`**

One row for `pick_select.py` in the same form as its neighbours (usage, what it writes, what it prints, its exit-2 cases), and the existing `gate.py`, `model.py`, `pick_assemble.py` and `render_pick.py` rows gain the new inputs, flags and refusals. One sentence in `docs/deep-research.md`: the ranking and the reason for every candidate are saved in `selection.json`, so the page shows the order that chose the finalists.

- [ ] **Step 4: Check the structure tests**

Run: `python -m pytest tests/test_skills_structure.py tests/test_page_help.py -q`
Expected: PASS (docstring contract for `pick_select.py`, the SKILL.md blocks, the page help text)

- [ ] **Step 5: Bump the version and the changelog**

Add a `## 1.19.0` section to `CHANGELOG.md` with one bullet per user-visible change: the selection record and the page order, the supported-labels rule with its legacy fallback, the declared central scenario, and assembly's refusals (stale model, no red-team run, unresolved NO_BEST_CASE). Set `.claude-plugin/plugin.json`'s `version` to `1.19.0`.

- [ ] **Step 6: Full verification**

Run: `python -m pytest tests -q -ra && ruff check lib skills/*/scripts tests && bash scripts/check-version.sh`
Expected: PASS, no lint findings, and the version check exits 0.

- [ ] **Step 7: Commit**

```bash
git add skills/stock-screener/SKILL.md skills/valuation/SKILL.md docs/scripts.md docs/deep-research.md CHANGELOG.md .claude-plugin/plugin.json
git commit -m "Deep research Phase 1: documents, sample and version for the selection record and the stricter gate (1.19.0)"
```

---

## Self-review notes

- **Spec coverage, Phase 1 only.** "Scenario identity and semantics" → Tasks 2 and 3. "Shared scenario selection" → Task 1. "Selection record" (record, its fields, hard assembly checks, page ranking) → Tasks 6, 7 and 9. "Evidence and completion" → only the arithmetic rerun, the digest, the red-team run and `NO_BEST_CASE` (Tasks 4 and 8); the ledger links and the growth best-case dated support are named in "Scope of this plan" as Phase 2's first work, because they change the `must_be_true` contract shared with `render_deep.py` and the ledger.
- **Deliberately unchanged:** `track_math.run_deep`'s comparison set (`supported`), the re-check path, the search budgets, the hurdle/floor/multiple, and every research role brief.
- **Type consistency:** `scenarios.split` returns scenario dicts (not names); `best`/`worst` take rows and a key; `selection.json` rows carry `rank`, `mechanical_rank`, `included`, `reason`, `card_version`, `eligibility` — the same names `pick_assemble.py` and `render_pick.py` read. `pick.json`'s key is `selection`.
- **Proportion:** ten tasks, one reviewable deliverable each; the only large test rewrite is `test_scripts_pick_assemble.py`, because its hand-written case files cannot pass a check that reruns the model.

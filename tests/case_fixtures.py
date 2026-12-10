"""Deep-valuation case folders for the tests: a real ``model.json`` valued by the engine.

A hand-written ``model.out.json`` cannot pass a check that reruns the model from its input, and a
hand-written annual return is a figure no arithmetic produced. So a fixture here names the value per
share it wants and lets ``deep_run.py`` produce everything else, which also gives exact arithmetic:
an ``asset`` segment carries the value per share with no distributions, so the annual return at
today's price is ``(value / price) ** (1 / horizon) - 1``.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

from scripts_util import load_script

HORIZON = 5
BUDGET_CAPS = {"forensic": 1, "claims": 3, "industry": 4, "segments": 1, "threads": 8, "threads_round2": 4, "red_team": 2}


def model_input(symbol: str, scen: list[tuple[str, float]], price: float) -> dict:
    """One asset segment per company; each scenario sets the whole value per share."""
    return {
        "symbol": symbol, "price": price, "shares_outstanding": 1, "years": HORIZON + 1, "horizon": HORIZON,
        "base_discount_rate": 0.09, "tax_rate": 0.21, "central": scen[0][0],
        "segments": [{"name": "Business", "kind": "asset", "value": 0}],
        "scenarios": [{"name": name, "overrides": {"Business": {"value": value}}} for name, value in scen],
    }


def rerun(case: Path, label: str) -> None:
    """Run deep_run.py's own main over the case, swallowing the JSON it prints.

    Public because a test that edits ``model.json`` has to value it again: the assembly refuses
    saved outputs that no longer match their input.
    """
    deep_run = load_script("valuation/scripts/deep_run.py")
    stdout = sys.stdout
    sys.stdout = io.StringIO()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            code = deep_run.main(["--case", str(case), "--label", label])
    finally:
        sys.stdout = stdout
    if code != 0:
        raise AssertionError(f"deep_run.py --label {label} exited {code} for {case}")


def write_case(cases: Path, symbol: str, scen: list[tuple[str, float]], price: float = 50.0,
               used: float | None = None, *, page: bool = True, red_team: bool = True) -> dict:
    """Write ``deep-SYMBOL/`` and value it: model.json, the engine's outputs, and a red-team run.

    ``scen`` is [(name, value_per_share)] with the central scenario first. ``used`` writes a case
    ``budget.json`` with that many thread searches spent. Returns {"values": {...}, "irrs": {...}}.
    """
    case = cases / f"deep-{symbol}"
    case.mkdir(parents=True, exist_ok=True)
    (case / "model.json").write_text(json.dumps(model_input(symbol, scen, price)), encoding="utf-8")
    rerun(case, "baseline")
    if red_team:
        rerun(case, "red-team")
    if page:
        (case / "page.json").write_text("{}", encoding="utf-8")
    if used is not None:
        (case / "budget.json").write_text(json.dumps({"plan": "valuation-picker", "caps": BUDGET_CAPS,
                                                      "used": {**{k: 0 for k in BUDGET_CAPS}, "threads": used}}), encoding="utf-8")
    return {"values": {name: value for name, value in scen},
            "irrs": {name: (value / price) ** (1 / HORIZON) - 1 for name, value in scen}}

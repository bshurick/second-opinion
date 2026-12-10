"""Which scenario plays which role in a deep valuation: the one definition shared by the deep
picker's gate, the re-check and the watchlist.

Pure functions: no network, no file I/O, no printing. Scripts fetch and hand a ``model.py`` output
(or a saved baseline's model) to these functions.
"""

from __future__ import annotations

import math

PRICE_TOLERANCE = 0.01  # a reference scenario is the one the price implies, give or take this much


def _finite(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def split(model: dict, price: float | None = None, strict: bool = True) -> dict:
    """Each scenario's role, by the model's own declarations.

    ``central`` is the scenario ``model["central"]`` names, else the first. ``gated`` is every
    scenario the picker's gate judges: all of them but the stress test and the reference scenarios,
    in model order, and always the central one. ``supported`` is every scenario but the references,
    which is what a re-check measures reported results against. ``stress`` is the compound test and
    ``reference`` the scenarios shown for comparison: ``None`` and ``[]`` when there are none.

    With ``strict``, a label is honoured only when the model carries the evidence for it: the stress
    test needs ``risk_ids`` naming at least two distinct risks, and a reference needs a value per
    share that is the price within ``PRICE_TOLERANCE``. An unsupported label is reported in
    ``unsupported`` and the scenario is gated like any other, so carrying the label cannot change a
    verdict.
    """
    raw = model.get("scenarios") if isinstance(model, dict) else None
    scen = [s for s in raw if isinstance(s, dict) and s.get("name")] if isinstance(raw, list) else []
    if not scen:
        raise ValueError("the model has no scenarios")
    if price is None:
        price = model.get("price")
    names = [s["name"] for s in scen]
    central = scen[names.index(model["central"])] if model.get("central") in names else scen[0]

    gated: list[dict] = []
    supported: list[dict] = []
    reference: list[dict] = []
    stress: dict | None = None
    unsupported: list[dict] = []
    for s in scen:
        # the central scenario cannot carry either label; model.py says so, and a model that
        # does anyway keeps its central role here rather than losing the verdict
        label = ("stress" if s.get("stress") is True else "reference" if s.get("reference") is True else None) if s is not central else None
        why = _unsupported(label, s, price) if label and strict else None
        if why:
            unsupported.append({"name": s["name"], "label": label, "why": why})
        elif label == "stress":
            stress = s
            supported.append(s)
            continue
        elif label == "reference":
            reference.append(s)
            continue
        gated.append(s)
        supported.append(s)
    return {"central": central, "gated": gated, "supported": supported, "stress": stress,
            "reference": reference, "unsupported": unsupported}


def _unsupported(label: str, scenario: dict, price: object) -> str | None:
    """Why a label's evidence is missing, or None when the model carries it."""
    if label == "reference":
        value = scenario.get("value_per_share")
        if not _finite(value) or not _finite(price) or float(price) <= 0:
            return "there is no price to check it against"
        if abs(float(value) / float(price) - 1) <= PRICE_TOLERANCE:
            return None
        return f"value {float(value):.2f} against a price of {float(price):.2f} is not what the price implies"
    raw = scenario.get("risk_ids")
    risks = {str(x) for x in raw if str(x).strip()} if isinstance(raw, list) else set()
    if not risks:
        return "no risk_ids"
    if len(risks) < 2:
        return "risk_ids names one risk; the compound test needs two"
    return None


def best(rows: list[dict], key: str = "value_per_share") -> dict | None:
    """The row with the highest finite ``key``, or None when no row has one."""
    known = [r for r in rows if _finite(r.get(key))]
    return max(known, key=lambda r: float(r[key])) if known else None


def worst(rows: list[dict], key: str = "value_per_share") -> dict | None:
    """The row with the lowest finite ``key``, or None when no row has one."""
    known = [r for r in rows if _finite(r.get(key))]
    return min(known, key=lambda r: float(r[key])) if known else None

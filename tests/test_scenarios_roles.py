"""scenarios.py: which scenario plays which role in a deep valuation (central, gated, stress, reference)."""

from __future__ import annotations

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


def test_a_label_on_the_central_scenario_is_ignored():
    m = model(("Base", {"value_per_share": 60.0, "stress": True, "risk_ids": ["rate", "credit"]}),
              ("Bear", {"value_per_share": 40.0}))
    roles = scenarios.split(m, strict=True)
    assert roles["central"]["name"] == "Base" and roles["stress"] is None
    assert [s["name"] for s in roles["gated"]] == ["Base", "Bear"]


def test_a_model_with_no_scenarios_is_a_value_error():
    for broken in ({}, {"scenarios": []}, {"scenarios": "Base"}):
        try:
            scenarios.split(broken)
        except ValueError as exc:
            assert "scenarios" in str(exc)
        else:
            raise AssertionError(f"{broken} should have raised")


def test_strict_mode_ignores_and_names_an_unsupported_stress_label():
    m = model(("Base", {"value_per_share": 60.0}), ("Storm", {"value_per_share": 20.0, "stress": True, "risk_ids": ["rate"]}))
    roles = scenarios.split(m, strict=True)
    assert roles["stress"] is None and [s["name"] for s in roles["gated"]] == ["Base", "Storm"]
    assert roles["unsupported"] == [{"name": "Storm", "label": "stress",
                                     "why": "risk_ids names one risk; the compound test needs two"}]


def test_strict_mode_ignores_and_names_a_reference_that_is_not_the_price():
    m = model(("Base", {"value_per_share": 60.0}), ("Implied", {"value_per_share": 20.0, "reference": True}))
    roles = scenarios.split(m, strict=True)
    assert roles["reference"] == [] and [s["name"] for s in roles["gated"]] == ["Base", "Implied"]
    assert roles["unsupported"][0]["why"] == "value 20.00 against a price of 50.00 is not what the price implies"


def test_strict_mode_honours_a_label_that_carries_its_evidence():
    m = model(("Base", {"value_per_share": 60.0}), ("Implied", {"value_per_share": 50.4, "reference": True}),
              ("Storm", {"value_per_share": 20.0, "stress": True, "risk_ids": ["rate", "credit"]}))
    roles = scenarios.split(m, strict=True)
    assert roles["unsupported"] == [] and roles["stress"]["name"] == "Storm"
    assert [s["name"] for s in roles["gated"]] == ["Base"]


def test_strict_mode_without_a_price_cannot_vouch_for_a_reference():
    m = model(("Base", {"value_per_share": 60.0}), ("Implied", {"value_per_share": 50.0, "reference": True}), price=None)
    roles = scenarios.split(m, strict=True)
    assert roles["reference"] == [] and roles["unsupported"][0]["why"] == "there is no price to check it against"


def test_strict_is_the_default():
    m = model(("Base", {"value_per_share": 60.0}), ("Storm", {"value_per_share": 20.0, "stress": True}))
    roles = scenarios.split(m)  # no strict argument: an unsupported label is not honoured
    assert roles["stress"] is None and roles["unsupported"][0]["why"] == "no risk_ids"


def test_a_bare_string_risk_ids_names_no_risks():
    m = model(("Base", {"value_per_share": 60.0}), ("Storm", {"value_per_share": 20.0, "stress": True, "risk_ids": "rate"}))
    roles = scenarios.split(m)
    assert roles["stress"] is None and roles["unsupported"][0]["why"] == "no risk_ids"

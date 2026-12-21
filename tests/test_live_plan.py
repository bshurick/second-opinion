"""The portfolio plan on the live app: holding values, weights and drift follow the tick; planned trades stay as built.

The page is rendered from the rebalancing sample, wrapped by ``page.live_document`` as the server does for a
generic page, and fed one session event with a new price through ``LIVE.apply``.
"""
from __future__ import annotations

import copy
import json

from second_opinion import page

from page_dom import requires_chrome
from scripts_util import PLUGIN_ROOT, load_script, run_json
from test_live_renderers import IDEMPOTENT, WAIT, _doc, _event, _run, _tick

SAMPLE = PLUGIN_ROOT / "docs/samples/rebalancing.json"
RENDER = "portfolio-plan/scripts/render.py"


def _plan() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _with_positions() -> dict:
    """The sample with the per-holding positions a plan may carry (units and build price per symbol)."""
    plan = _plan()
    plan["positions"] = [
        {"symbol": "AAPL", "units": 100.0, "price": 232.0, "account": "Sample Brokerage"},
        {"symbol": "VTI", "units": 400.0, "price": 312.0, "account": "Sample Brokerage"},
        {"symbol": "VTI", "units": 300.0, "price": 312.0, "account": "Sample 401(k)"},
        {"symbol": "VXUS", "units": 600.0, "price": 68.0, "account": "Sample Roth IRA"},
    ]
    return plan


def _page(plan: dict) -> str:
    return load_script(RENDER).build(plan)


# every allocation row as {key: [cell texts]}; the total-value tile; the planned cards' marks
READ = ("({rows: Object.fromEntries([...document.querySelectorAll('#allocation tbody tr')].map(r => [r.children[0].textContent,"
        " [...r.children].map(c => c.textContent)])),"
        " total: [...document.querySelectorAll('[data-live=plan][data-field=total]')].map(n => n.textContent),"
        " live: ['allocation', 'drift'].every(i => !!document.getElementById(i).closest('[data-live-card]')),"
        " fixed: ['trades-card', 'post-card', 'cash-card'].every(i => document.getElementById(i).hasAttribute('data-static')),"
        " trades: document.getElementById('trades').textContent, post: document.getElementById('post').textContent})")


@requires_chrome
def test_plan_holding_value_and_weight_follow_the_tick(tmp_path) -> None:
    # VXUS is international's only member: 600 units at the $68 build price ($40,800); at $80 it is $48,000
    r = _tick(_page(_plan()), tmp_path, "VXUS", 80.0, READ)
    b, a = r["before"], r["after"]
    assert b["rows"]["international"][2:4] == ["$40,800.00", "9.8%"]
    assert a["rows"]["international"][2:4] == ["$48,000.00", "11.3%"]     # 48,000 / 424,700
    assert b["total"] == ["$417,500.00"] and a["total"] == ["$424,700.00"]
    # cash keeps its value; only its share of the larger total moves
    assert a["rows"]["CASH"][2] == b["rows"]["CASH"][2] == "$26,715.00"
    # the planned trades and the after-trades split stay as built
    assert a["trades"] == b["trades"] and a["post"] == b["post"]
    assert a["live"] and a["fixed"]


@requires_chrome
def test_plan_group_of_several_holdings_follows_its_members(tmp_path) -> None:
    # AAPL is one of seven US equities members: 100 units, $232 → $250 adds $1,800 to the group
    r = _tick(_page(_with_positions()), tmp_path, "AAPL", 250.0, READ)
    assert r["before"]["rows"]["US equities"][2] == "$279,685.00"
    assert r["after"]["rows"]["US equities"][2] == "$281,485.00"
    assert r["after"]["total"] == ["$419,300.00"]


@requires_chrome
def test_plan_static_page_shows_the_build_values(tmp_path) -> None:
    r = _run(page.standalone(_page(_plan())), tmp_path, f"return {READ};")
    for a in _plan()["allocation"]:
        row = r["rows"][a["key"]]
        assert row[2] == f"${a['value']:,.2f}" and row[3] == f"{100 * a['weight']:.1f}%"
    assert r["total"] == ["$417,500.00"]


@requires_chrome
def test_plan_redraws_idempotently(tmp_path) -> None:
    r = _run(page.standalone(_page(_with_positions())), tmp_path, IDEMPOTENT)
    assert r["same"] and r["parts"] >= 1
    ticked = f"LIVE.apply({json.dumps(_event('AAPL', 250.0))}); {WAIT}" + IDEMPOTENT
    r = _run(_doc(_page(_with_positions())), tmp_path, ticked)
    assert r["same"] and r["parts"] >= 1


def test_plan_cli_names_the_symbols_that_tick(tmp_path, capsys) -> None:
    src = tmp_path / "plan.json"
    src.write_text(json.dumps(_plan()))
    rc, res = run_json(load_script(RENDER), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    # without positions only one-member groups priced by a trade can tick
    assert rc == 0 and res["live"] == "BND,VXUS"
    plan = _with_positions()
    plan["allocation"] = copy.deepcopy(plan["allocation"])
    next(a for a in plan["allocation"] if a["key"] == "bonds")["members"].append("SPAXX")
    plan["positions"] += [{"symbol": "BND", "units": 950.0, "price": 74.0},      # bonds now has two members: BND needs its own units
                          {"symbol": "SPAXX", "units": 1000.0, "price": 1.0}]    # a money-market fund stays fixed
    src.write_text(json.dumps(plan))
    rc, res = run_json(load_script(RENDER), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 0 and res["live"] == "AAPL,BND,VTI,VXUS"
    src.write_text(json.dumps({**_plan(), "allocation": [a for a in _plan()["allocation"] if a["key"] == "CASH"], "trades": []}))
    rc, res = run_json(load_script(RENDER), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 0 and res["live"] == ""

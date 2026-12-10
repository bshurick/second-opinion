#!/usr/bin/env python3
"""Usage: pick_select.py --run DIR [--include SYM[,SYM...]] [--overrides FILE] [--as-of YYYY-MM-DD]

The deep picker's selection record: who was read, what the reader scored, what the deterministic
data said, and which names the coordinator made finalists — written between the quick reads and the
deep valuations, so the ranking that chose the finalists is on disk and the page shows that order.
Nothing is fetched.

Reads, from the run folder: ``cards/<TICKER>.json`` (the quick reader's scored card; a
``*.data.json`` is not a card), ``cards/<TICKER>.data.json`` (the fetched figures, the hint, the
balance-sheet check), ``pool.json`` (``held``, ``themes``, ``contrarian``, ``market_cap``),
``run.json`` (``value`` or ``growth``) and ``context/themes.json`` for a growth run's theme
crowding. ``--overrides`` names the coordinator's own file (default ``DIR/selection-in.json`` when
it exists).

    {"readers": {"SYM": {"reader": "quick-reader-1", "rubric": "quick-read-v1"}},
     "contradicts": {"SYM": [{"claim", "source", "date"}]},
     "overrides": {"SYM": {"reason": "DATE: ...", "adjusted_return": 0.11, "delta": 1}},
     "reasons": {"SYM": "why this one is in or out"}}

Writes ``DIR/selection.json``::

    {"version": 1, "as_of", "profile", "policy": {"rank": "coordinator", "mechanical": "price-first",
     "rubric": "quick-read-v1"}, "candidates": [<row>], "checks": [{"rule", "status", "detail"}]}

Each row: ``ticker``, ``name``, ``industry``, ``origin``, ``held``, ``card`` (the card's file name,
``BRK.B.json`` for a dotted ticker), ``card_version`` (``sha256:<hex>`` of the card file, so a card
edited after the selection is noticed), ``reader``,
``rubric_version``, ``hint`` (``{"field": "value_hint"|"upside_hint", "value"}``), ``score`` (the
card's price score: ``value``, or ``upside`` in a growth run), ``score_delta`` (score against the
hint), ``adjusted_return`` (the data file's ``quick_value.irr_5y``, or a growth run's
``yardstick.growth_for_upside``, unless an override supplies one), ``evidence`` (the card's claims,
plus any the coordinator recorded as contradicting), ``eligibility`` (``{"card", "leverage",
"data"}``), ``features`` (the four scores, their total, and the figures the selector may weigh),
``override`` (the coordinator's dated reason, adjusted return and delta, or null),
``mechanical_rank`` (price score first, then quality, direction and tailwind, then the ticker),
``rank`` (1-based in the coordinator's ``--include`` order, null when excluded), ``included`` and
``reason``.

A price score raised above its hint on a finalist is an override, and needs all three of a dated
reason, a numeric adjusted return and the score delta. A card that is not a finalist keeps its
score and its recorded delta without an override: the score decides its place on the page's list,
not a pick, and the delta is on the record so the choice is still auditable. A card
whose ``quick_value`` disagrees with its data file (beyond a cent or 1%), a card with a score
outside 1-5 or an undated evidence claim, and an included name whose ``leverage.ok`` is false are
all exit 2: the selection never quietly includes a name an available rule excludes.

``checks`` reports the composition rules in their conditional form — industry diversity (at most
two finalists from one industry), theme concentration (at most two sharing a theme; a growth run
allows at most one from a ``crowded`` theme), a contrarian when one survives, and in a growth run a
less-watched finalist when one with an ``upside`` of 3 or more exists. A failing check is reported,
never fatal: it is for the coordinator's judgement and the page's notes.

Prints {"out", "as_of", "profile", "included", "excluded", "checks", "comparison", "flags"}. Each
row also carries ``preflight``: the quick value's bear, central and bull cases as annual returns at
today's price, a ranking aid the coordinator compares across batches and never a gate. ``comparison``
is that evidence as one compact table over every candidate in rank order. Exit 2 with
{"error": "..."} on a run folder with no cards, a malformed or unknown include, a bad override, a
disagreeing or invalid card, or a levered name added to the finalists. stdin is unused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

import growth  # noqa: E402
from second_opinion import output, selection  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

RUBRIC = "quick-read-v1"
PREFLIGHT_YEARS = 5  # the quick value's fair values are a five-year view, like the horizon
PRICE_SCORES = ("value", "upside")
PRICE_FIELD = {"value": "value_hint", "upside": "upside_hint"}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
OVERRIDE_KEYS = ("reason", "adjusted_return", "delta")


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"pick_select.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="pick_select.py", add_help=False)
    p.add_argument("--run", required=True)
    p.add_argument("--include", default=None, metavar="SYM,SYM")
    p.add_argument("--overrides")
    p.add_argument("--as-of", dest="as_of")
    return p


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ticker(v: object) -> str:
    """A ticker as the pool and the cards write it (BRK-B), so a dotted card file still matches."""
    return str(v or "").strip().upper().replace(".", "-")


def _cards(run_dir: Path, flags: list[dict]) -> list[tuple[str, dict, Path]]:
    """Every scored card in the run folder; an unreadable one is named in ``flags`` and left out."""
    out = []
    for path in sorted((run_dir / "cards").glob("*.json")):
        if path.name.endswith(".data.json"):
            continue
        card = _read(path)
        if isinstance(card, dict):
            out.append((_ticker(card.get("ticker") or path.stem), card, path))
        else:
            flags.append({"code": "CARD_SKIPPED", "message": f"cards/{path.name} is not a JSON object, so it is not in the selection"})
    return out


def _include(ns, cards: dict[str, dict]) -> list[str]:
    raw = ns.include
    if raw is None or not str(raw).strip():
        raise InvalidInput("--include names the finalists in the coordinator's order, as SYM,SYM")
    seen: list[str] = []
    for part in str(raw).split(","):
        symbol = _ticker(part)
        if not symbol:
            continue
        if symbol in seen:
            raise InvalidInput(f"{symbol} is given twice in --include")
        if symbol not in cards:
            raise InvalidInput(f"{symbol} is in --include but has no cards/{symbol}.json")
        seen.append(symbol)
    if not seen:
        raise InvalidInput("--include names the finalists in the coordinator's order, as SYM,SYM")
    return seen


def preflight(data: dict) -> dict:
    """Each quick-value case as an annual return at today's price: a ranking aid, not a gate.

    The quick value is crude (it caps growth at 15% and averages four years of cash margin), so it
    is recorded beside the score for the coordinator to compare across batches and never used to
    drop a candidate: a company the crude model cannot value is one that needs the deep look.
    """
    quick = data.get("quick_value") if isinstance(data.get("quick_value"), dict) else {}
    price = data.get("price")
    out = {"bear": None, "central": None, "bull": None}
    if not _is_num(price) or float(price) <= 0:
        return out
    for name, key in (("bear", "bear"), ("central", "base"), ("bull", "bull")):
        value = quick.get(key)
        if _is_num(value) and float(value) > 0:
            out[name] = round((float(value) / float(price)) ** (1 / PREFLIGHT_YEARS) - 1, 4)
    return out


def _card_problem(card: dict, field: str) -> str | None:
    """Why the card is not usable as a score, or None."""
    scores = card.get("scores")
    if not isinstance(scores, dict):
        return "scores must be an object"
    for key in (field, "quality", "direction", "tailwind"):
        v = scores.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
            return f"score {key} must be a whole number from 1 to 5"
    for i, e in enumerate(card.get("evidence") or []):
        if not isinstance(e, dict) or not all(e.get(k) for k in ("claim", "source", "date")):
            return f"evidence[{i}] needs a claim, a source and a date"
    return None


def _override(overrides: dict, symbol: str, delta: int) -> tuple[dict | None, str | None]:
    """The coordinator's override for one symbol, or the reason it does not stand."""
    if not overrides:
        return None, None
    raw = overrides.get(symbol)
    if raw is None:
        return None, None
    missing = [k for k in OVERRIDE_KEYS if raw.get(k) is None]
    if missing:
        return None, f"the override for {symbol} needs {', '.join(missing)}"
    if not DATE_RE.search(str(raw["reason"])):
        return None, f"the override for {symbol} needs a dated reason (YYYY-MM-DD and what happened)"
    adjusted = raw["adjusted_return"]
    if isinstance(adjusted, bool) or not _is_num(adjusted):
        return None, f"the override for {symbol} needs a numeric adjusted_return"
    if isinstance(raw["delta"], bool) or not isinstance(raw["delta"], int) or raw["delta"] != delta:
        return None, f"the override for {symbol} records a delta of {raw['delta']!r}, but its score is {delta} above the hint"
    return raw, None


def _checks(rows: list[dict], pool: dict, profile: str, crowding: dict) -> list[dict]:
    """The composition rules, in their conditional form: reported, never fatal."""
    included = [r for r in rows if r["included"]]
    out = []
    by_industry: dict[str, int] = {}
    for r in included:
        by_industry[r["industry"] or "none"] = by_industry.get(r["industry"] or "none", 0) + 1
    worst = max(by_industry.items(), key=lambda kv: kv[1]) if by_industry else ("none", 0)
    out.append({"rule": "industry-diversity", "status": "fail" if worst[1] > 2 else "pass",
                "detail": f"{worst[1]} finalists in {worst[0]}; at most 2 from one industry"})

    by_theme: dict[str, int] = {}
    for r in included:
        for theme in r["features"].get("themes") or []:
            by_theme[theme] = by_theme.get(theme, 0) + 1
    # Two rules, both reported: no more than two finalists on one theme, and in a growth run no
    # more than one on a theme the scout marked crowded. One crowded finalist is within the rule.
    top = max(by_theme.items(), key=lambda kv: kv[1]) if by_theme else ("none", 0)
    crowded = [(t, n) for t, n in by_theme.items() if crowding.get(t) == "crowded" and n > 1] if profile == "growth" else []
    if crowded:
        out.append({"rule": "theme-concentration", "status": "fail",
                    "detail": f"{crowded[0][1]} finalists in the crowded theme {crowded[0][0]}; at most one is allowed"})
    else:
        out.append({"rule": "theme-concentration", "status": "fail" if top[1] > 2 else "pass",
                    "detail": f"{top[1]} finalists on {top[0]}; at most 2 riding one theme"})

    if any((n.get("contrarian") or False) for n in pool.get("names") or [] if isinstance(n, dict)):
        has = any(r["features"].get("contrarian") for r in included)
        out.append({"rule": "contrarian", "status": "pass" if has else "fail",
                    "detail": "a contrarian industry survived, so one belongs among the finalists" if not has else "a contrarian is a finalist"})

    if profile == "growth":
        strong = [r for r in included if _is_num(r["score"]) and r["score"] >= 3]
        if strong:
            watched = [r for r in included if r["features"].get("less_watched")]
            out.append({"rule": "less-watched", "status": "pass" if watched else "fail",
                        "detail": "a finalist with an upside of 3 or more, so one covered by at most 15 analysts or worth under $20B belongs among them"
                        if not watched else "a less-watched finalist is among them"})
    return out


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    run_dir = Path(ns.run).expanduser()
    if not run_dir.is_dir():
        raise InvalidInput(f"{run_dir} is not a run folder")
    profile = growth.run_profile(run_dir)  # value without run.json
    field = "upside" if profile == "growth" else "value"
    hint_field = PRICE_FIELD[field]

    flags: list[dict] = []
    found = _cards(run_dir, flags)
    if not found:
        raise InvalidInput(f"{run_dir} has no cards/*.json; run cards.py and the quick readers first")
    cards = {t: card for t, card, _ in found}
    include = _include(ns, cards)

    overrides_path = Path(ns.overrides).expanduser() if ns.overrides else run_dir / "selection-in.json"
    coordinator = _read(overrides_path) if overrides_path.is_file() else {}
    if not isinstance(coordinator, dict):
        coordinator = {}
    overrides = coordinator.get("overrides") if isinstance(coordinator.get("overrides"), dict) else {}
    readers = coordinator.get("readers") if isinstance(coordinator.get("readers"), dict) else {}
    contradicts = coordinator.get("contradicts") if isinstance(coordinator.get("contradicts"), dict) else {}
    reasons = coordinator.get("reasons") if isinstance(coordinator.get("reasons"), dict) else {}

    pool = _read(run_dir / "pool.json")
    pool = pool if isinstance(pool, dict) else {}
    pool_rows = {_ticker(n.get("ticker")): n for n in pool.get("names") or [] if isinstance(n, dict)}
    crowding = {}
    themes_file = _read(run_dir / "context" / "themes.json")
    for theme in (themes_file or {}).get("themes") or [] if isinstance(themes_file, dict) else []:
        if isinstance(theme, dict) and theme.get("theme"):
            crowding[str(theme["theme"])] = theme.get("crowding")

    rows: list[dict] = []
    for symbol, card, path in found:
        data = _read(run_dir / "cards" / f"{symbol}.data.json")
        data = data if isinstance(data, dict) else {}
        pool_row = pool_rows.get(symbol, {})
        hint = data.get(hint_field)
        hint = hint if isinstance(hint, int) and not isinstance(hint, bool) else None
        scores = card.get("scores") if isinstance(card.get("scores"), dict) else {}
        score = scores.get(field)
        score = score if isinstance(score, int) and not isinstance(score, bool) else None
        delta = (score - hint) if score is not None and hint is not None else None
        problem = _card_problem(card, field)
        if problem:  # a card that does not carry a usable score is fixed first: no override can rescue it
            raise InvalidInput(f"{symbol}: {problem}")
        agrees = selection.quick_value_agrees(card, data)
        leverage = (data.get("leverage") or {}).get("ok") if isinstance(data.get("leverage"), dict) else None
        quick = data.get("quick_value") if isinstance(data.get("quick_value"), dict) else {}
        yardstick = data.get("yardstick") if isinstance(data.get("yardstick"), dict) else {}
        adjusted = quick.get("irr_5y") if profile == "value" else yardstick.get("growth_for_upside")
        override = None
        if symbol in include and delta is not None and delta > 0:
            override, why = _override(overrides, symbol, delta)
            if why:
                raise InvalidInput(f"{symbol}: {why}")
            if override is None:
                raise InvalidInput(f"{symbol}: its {field} score of {score} is {delta} above the {hint_field} of {hint}, so it needs an override with a dated reason, an adjusted_return and a delta of {delta}")
        elif symbol in include:
            override, _ = _override(overrides, symbol, delta if delta is not None else 0)
        if override is not None:
            adjusted = override["adjusted_return"]
        elif isinstance(overrides.get(symbol), dict):
            adjusted = overrides[symbol].get("adjusted_return", adjusted)
        if not agrees:
            raise InvalidInput(f"{symbol}: the card's quick value disagrees with cards/{symbol}.data.json; rescore the card from the data file")
        if symbol in include and leverage is False:
            raise InvalidInput(f"{symbol}: leverage is false ({(data.get('leverage') or {}).get('why') or 'over its limit'}), and a levered name is never a finalist")
        total = sum(v for v in (scores.get(k) for k in ("quality", "direction", "tailwind", field))
                    if isinstance(v, int) and not isinstance(v, bool))
        rows.append({
            "ticker": symbol, "name": card.get("name") or pool_row.get("name"),
            "industry": card.get("industry") or pool_row.get("industry"), "origin": card.get("origin") or pool_row.get("origin"),
            "held": bool(pool_row.get("held", card.get("held", False))),
            "card": path.name,
            "card_version": selection.card_version(path),
            "reader": (readers.get(symbol) or {}).get("reader", "unrecorded"),
            "rubric_version": (readers.get(symbol) or {}).get("rubric", RUBRIC),
            "hint": {"field": hint_field, "value": hint},
            "score": score, "score_delta": delta,
            "adjusted_return": adjusted,
            "evidence": {"supports": list(card.get("evidence") or []),
                         "contradicts": list(contradicts.get(symbol) or [])},
            "eligibility": {"card": "ok", "leverage": "high" if leverage is False else "unknown" if leverage is None else "ok",
                            "data": "ok"},
            "preflight": preflight(data),
            "features": {"prospects": data.get("prospects"), "preflight": preflight(data),
                         "quality": scores.get("quality"), "direction": scores.get("direction"),
                         "tailwind": scores.get("tailwind"), field: score, "total": total,
                         "irr_5y": quick.get("irr_5y"), "net_debt_to_ebitda": (data.get("leverage") or {}).get("net_debt_to_ebitda"),
                         "analysts": (data.get("analysts") or {}).get("count"), "market_cap": pool_row.get("market_cap"),
                         "contrarian": bool(pool_row.get("contrarian")), "themes": list(pool_row.get("themes") or [])},
            "override": None if override is None else {"reason": override["reason"],
                                                       "adjusted_return": override["adjusted_return"], "delta": override["delta"]},
            "included": symbol in include,
            "reason": reasons.get(symbol) or (
                "a finalist, in the coordinator's order" if symbol in include else "not a finalist"),
        })

    ranked = sorted(rows, key=lambda r: (-(r["score"] if _is_num(r["score"]) else -1),
                                         -(r["features"]["quality"] if _is_num(r["features"]["quality"]) else -1),
                                         -(r["features"]["direction"] if _is_num(r["features"]["direction"]) else -1),
                                         -(r["features"]["tailwind"] if _is_num(r["features"]["tailwind"]) else -1),
                                         r["ticker"]))
    for i, row in enumerate(ranked, start=1):
        row["mechanical_rank"] = i
        row["rank"] = include.index(row["ticker"]) + 1 if row["included"] else None
        if row["features"].get("analysts") is not None or row["features"].get("market_cap") is not None:
            watched = row["features"].get("analysts")
            cap = row["features"].get("market_cap")
            row["features"]["less_watched"] = (isinstance(watched, int) and not isinstance(watched, bool) and watched <= 15) \
                or (_is_num(cap) and cap < 20e9)

    checks = _checks(ranked, pool, profile, crowding)
    comparison = [{"ticker": r["ticker"], "rank": r["rank"], "mechanical_rank": r["mechanical_rank"],
                   "price_score": r["score"], "hint": (r["hint"] or {}).get("value"), "delta": r["score_delta"],
                   "irr_5y": r["features"].get("irr_5y"), "preflight_central": (r["preflight"] or {}).get("central"),
                   "prospects_passed": ((r["features"].get("prospects") or {}) or {}).get("tests_passed"),
                   "included": r["included"]} for r in ranked]
    as_of = ns.as_of or dt.date.today().isoformat()
    try:
        dt.date.fromisoformat(as_of)
    except ValueError as exc:
        raise InvalidInput(f"--as-of must be YYYY-MM-DD, got {as_of!r}") from exc
    record = {"version": 1, "as_of": as_of, "profile": profile,
              "policy": {"rank": "coordinator", "mechanical": "price-first", "rubric": RUBRIC},
              "candidates": ranked, "checks": checks}
    out = run_dir / "selection.json"
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"out": str(out), "as_of": as_of, "profile": profile, "included": include,
            "excluded": [r["ticker"] for r in ranked if not r["included"]], "checks": checks, "comparison": comparison,
            "flags": flags + [{"code": "SELECTION_CHECK", "message": f"{c['rule']}: {c['detail']}"}
                              for c in checks if c["status"] == "fail"]}


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())

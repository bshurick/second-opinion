"""The rules a selection record and the deep picker's assembly both apply to a scored card.

Pure functions: no network, no file I/O beyond reading the bytes of a file handed to them.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

QUICK_VALUE_TOLERANCE = 0.01  # a cent, or 1% of the data file's figure, whichever is larger


def card_version(path: Path) -> str:
    """``sha256:<hex>`` of a card file's bytes, so a card edited after the selection is noticed."""
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def quick_value_agrees(card: dict, data: dict) -> bool:
    """The card's quick value against the data file's: a cent, or 1% of the data's figure.

    A card states ``{"fair_value", "irr_5y"}`` for the reader to reason from; the data file carries
    the same figures as ``quick_value.base`` and ``quick_value.irr_5y``. A card that has drifted
    from its source is a card scored on numbers the company did not report.
    """
    stated, fetched = card.get("quick_value"), data.get("quick_value")
    if not isinstance(stated, dict) or not isinstance(fetched, dict):
        return True  # nothing to compare: a bank, a REIT, or a card written before the figures
    for mine, theirs in (("fair_value", "base"), ("irr_5y", "irr_5y")):
        a, b = stated.get(mine), fetched.get(theirs)
        if a is None or b is None:
            continue
        if not _num(a) or not _num(b):
            return False
        if abs(float(a) - float(b)) > max(QUICK_VALUE_TOLERANCE, abs(float(b)) * 0.01):
            return False
    return True

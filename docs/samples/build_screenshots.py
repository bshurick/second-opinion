#!/usr/bin/env python3
"""Usage: build_screenshots.py [--only NAME ...] [--chrome PATH] [--keep-html DIR]

Renders the README screenshots in ``docs/images/`` from the fictional sample results in this
directory. Every page goes through the skill's real renderer; nothing is fetched and no user
data is read, so the images show the made-up household in ``HOUSEHOLD.md`` and nothing else.

Each page is wrapped in a light-theme document, captured with headless Google Chrome at 1280 CSS px
wide and 2x scale, trimmed of trailing background, cut at the page's ``crop`` height (CSS px) when
one is set (moved up to the nearest blank gap so no card is sliced), and saved as an optimized 256-colour PNG.

The brief, market, valuation and rebalancing pages are shot as live pages, as the live server serves them during US market hours:
wrapped in the live layer with no server behind it and fed one session event whose prices are the samples' own,
so the figures match the fixtures and the status bar, edges, chips and card order show. Times show in
``TZ`` (America/Los_Angeles) and motion is reduced, so the shot does not catch a pulse or a flash mid-way.

Needs Google Chrome (or ``--chrome`` / ``$CHROME``) and Pillow. Run it after changing a renderer or a
sample fixture, then commit the updated PNGs.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parents[1]
IMAGES = PLUGIN_ROOT / "docs" / "images"
TZ = "America/Los_Angeles"
EVENT_AFTER_S = 5 * 60  # the sample session event lands five minutes after the page was built

# name -> (kind, the fixture whose as_of is the build time): pages shot live
LIVE: dict[str, tuple[str, str]] = {
    "portfolio-brief": ("brief", "portfolio-brief.json"),
    "market-flows": ("market", "market-indices.json"),
    # generic live pages (kind "page"): their symbols tick at the sample's own prices
    "valuation": ("page", "valuation.json"),
    "rebalancing": ("page", "rebalancing.json"),
}
SAMPLE_BUILT = "portfolio-brief.json"  # a fixture with no as_of takes the brief sample's build time

WIDTH = 1280  # CSS px; the page body caps itself at 1120 and centers
SCALE = 2
WINDOW_HEIGHT = 7000  # tall enough for every page; trailing background is trimmed
PAGE_BG = (0xF7, 0xF7, 0xF5)  # --page in the light theme (lib/second_opinion/page.py)

# name -> (renderer under skills/, its arguments relative to this directory, crop height in CSS px or None)
PAGES: dict[str, tuple[str, list[str], int | None]] = {
    "portfolio-brief": ("portfolio-analysis/scripts/render_brief.py", ["--in", "portfolio-brief.json", "--summary", "portfolio-brief-summary.json", "--history", "portfolio-brief-history.json"], 2290),
    "risk-analysis": ("risk-analysis/scripts/render.py", ["--in", "risk-analysis.json"], 2260),
    "valuation": ("valuation/scripts/render.py", ["--in", "valuation.json"], 1380),
    "retirement": ("retirement/scripts/render.py", ["--in", "retirement.json"], 1780),
    "rebalancing": ("portfolio-plan/scripts/render.py", ["--in", "rebalancing.json"], 1660),
    "spending": ("spending/scripts/render.py", ["--in", "spending-month.json", "--changes", "spending-changes.json"], 1860),
    "market-flows": ("market-analysis/scripts/render.py", ["--in", "market-flows.json", "--indices", "market-indices.json", "--summary", "market-summary.json"], 4070),  # live order: through Positioning
    # Uncropped, unlike every page above. This skill's point is that each figure ships
    # with the disclosure that bounds it, and those run to the end: the circularity note
    # at 3321 and the whole assumptions section from 3439 to 5931. Cropping at the ~2290
    # the other pages use would have shown the numbers and none of the caveats, and even
    # 4200 cut the assumptions off mid-section. It sits in a collapsed block, so the
    # length costs the reader nothing until they open it.
    "fixed-income": ("fixed-income/scripts/render.py", ["--in", "fixed-income.json"], None),
}

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
]


def find_chrome(explicit: str | None) -> str:
    for candidate in [explicit, os.environ.get("CHROME"), *CHROME_CANDIDATES]:
        if not candidate:
            continue
        found = candidate if Path(candidate).exists() else shutil.which(candidate)
        if found:
            return found
    sys.exit("Google Chrome not found; pass --chrome PATH or set CHROME")


def render_page(renderer: str, args: list[str], out: Path) -> None:
    script = PLUGIN_ROOT / "skills" / renderer
    resolved = [str(HERE / a) if a.endswith(".json") else a for a in args]
    proc = subprocess.run(
        [sys.executable, str(script), *resolved, "--out", str(out)],
        capture_output=True, text=True, cwd=PLUGIN_ROOT,
    )
    if proc.returncode != 0:
        sys.exit(f"{renderer} exited {proc.returncode}: {proc.stdout.strip()} {proc.stderr.strip()}")


def wrap_light(fragment: Path, page: Path) -> None:
    """The renderer emits a fragment the Artifact host wraps; wrap it the same way, pinned to light."""
    body = fragment.read_text(encoding="utf-8")
    page.write_text(
        '<!doctype html>\n<html lang="en" data-theme="light">\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n{body}\n</html>\n',
        encoding="utf-8",
    )


def _quote(price: float, day: float | None, at: str) -> dict:
    """A delayed quote at ``price``; ``day`` is the day's change as a fraction, which sets the previous close."""
    prev = price / (1 + (day or 0))
    return {"price": price, "previous_close": prev, "change_pct": None, "source": "yahoo", "realtime": False, "as_of": at}


def session_event(kind: str, data: dict, at: str) -> dict:
    """One session event at the samples' own prices: nothing moves, but the page goes live. ``derived`` is empty,
    so every figure stays as rendered; the quotes are what the status bar, chips and edges key on."""
    quotes: dict[str, dict] = {}
    if kind == "page":
        for sym, price in page_prices(data).items():
            quotes[sym] = _quote(price, None, at)
        return {"t": at, "phase": "session", "frozen": False, "source": "delayed", "quotes": quotes, "derived": {"quotes": quotes}}
    if kind == "brief":
        for p in data.get("positions") or []:
            if p.get("symbol") and p.get("price"):
                quotes[p["symbol"]] = _quote(p["price"], p.get("day_change_pct"), at)
    else:
        rows = [r for k in ("indices", "sectors", "rates") for r in data.get(k) or []] + list((data.get("macro") or {}).values())
        for r in rows:
            if isinstance(r, dict) and r.get("symbol") and r.get("last"):
                quotes[r["symbol"]] = _quote(r["last"], (r.get("day_change_pct") or 0) / 100, at)
    return {"t": at, "phase": "session", "frozen": False, "source": "delayed", "quotes": quotes, "derived": {}}


def page_prices(data: dict) -> dict[str, float]:
    """A generic page's symbols at their build prices: one priced symbol (valuation), else the plan's holdings."""
    if data.get("symbol") and data.get("price"):
        return {str(data["symbol"]).upper(): float(data["price"])}
    import importlib.util
    spec = importlib.util.spec_from_file_location("plan_render", PLUGIN_ROOT / "skills/portfolio-plan/scripts/render.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return {sym: h["price"] for sym, h in mod.live_holdings(data).items()}


def wrap_live(fragment: Path, page: Path, kind: str, fixture: str) -> None:
    """The live server's document for this page, pinned to light, with the sample session event applied on load."""
    from datetime import datetime, timedelta

    sys.path.insert(0, str(PLUGIN_ROOT / "lib"))
    from second_opinion import page as page_mod

    data = json.loads((HERE / fixture).read_text(encoding="utf-8"))
    built = data.get("as_of") or json.loads((HERE / SAMPLE_BUILT).read_text(encoding="utf-8"))["as_of"]
    at = (datetime.fromisoformat(built) + timedelta(seconds=EVENT_AFTER_S)).isoformat(timespec="seconds")
    extra = {"arrange": False, "rerun": "the skill that built it"} if kind == "page" else {}
    doc = page_mod.live_document(fragment.read_text(encoding="utf-8"), stream_url="", built_at=built,
                                 holdings_as_of=built if kind == "brief" else None, **extra)
    doc = doc.replace('<html lang="en" data-live>', '<html lang="en" data-live data-theme="light">', 1)
    feed = json.dumps(session_event(kind, data, at)).replace("<", "\\u003c")
    i = doc.rindex("</body>")
    page.write_text(doc[:i] + f"<script>LIVE.apply({feed});</script>\n" + doc[i:], encoding="utf-8")


def capture(chrome: str, page: Path, png: Path, live: bool = False) -> None:
    proc = subprocess.run(
        [
            chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--force-color-profile=srgb", f"--force-device-scale-factor={SCALE}",
            f"--window-size={WIDTH},{WINDOW_HEIGHT}", "--virtual-time-budget=3000",
            *(["--force-prefers-reduced-motion"] if live else []),
            f"--screenshot={png}", page.as_uri(),
        ],
        capture_output=True, text=True, timeout=120, env={**os.environ, "TZ": TZ},
    )
    if not png.exists():
        sys.exit(f"Chrome did not write {png}: {proc.stderr.strip()[-400:]}")


def trim_and_save(raw: Path, dest: Path, crop: int | None) -> tuple[int, int]:
    from PIL import Image  # only the image step needs Pillow; tests import PAGES without it

    img = Image.open(raw).convert("RGB")
    w, h = img.size
    px = img.load()
    bottom = h
    step = SCALE * 4
    for y in range(h - 1, -1, -step):  # walk up from the bottom until a row differs from the page colour
        if any(px[x, y] != PAGE_BG for x in range(0, w, step)):
            bottom = min(h, y + 32 * SCALE)
            break
    if crop is not None and crop * SCALE < bottom:
        y = crop * SCALE
        blank = lambda row: all(px[x, row] == PAGE_BG for x in range(0, w, step))  # noqa: E731
        while y > 0 and not blank(y):
            y -= SCALE  # climb into the plain page background between two cards
        while y > 0 and blank(y):
            y -= SCALE  # then to the last row of the card above that gap
        bottom = min(bottom, y + 12 * SCALE)
    img = img.crop((0, 0, w, bottom))
    dest.parent.mkdir(parents=True, exist_ok=True)
    # 256 colours without dithering keeps text and flat chart fills crisp at about a third of the size
    img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dest, optimize=True)
    return img.size


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--only", nargs="*", choices=sorted(PAGES), help="build just these pages")
    p.add_argument("--chrome", help="path to a Chrome or Chromium binary")
    p.add_argument("--keep-html", help="also keep the wrapped HTML pages in this directory")
    a = p.parse_args(argv)
    chrome = find_chrome(a.chrome)
    names = a.only or list(PAGES)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in names:
            renderer, args, crop = PAGES[name]
            fragment, page, raw = work / f"{name}.fragment.html", work / f"{name}.html", work / f"{name}.raw.png"
            render_page(renderer, args, fragment)
            if name in LIVE:
                wrap_live(fragment, page, *LIVE[name])
            else:
                wrap_light(fragment, page)
            if a.keep_html:
                Path(a.keep_html).mkdir(parents=True, exist_ok=True)
                shutil.copy(page, Path(a.keep_html) / page.name)
            capture(chrome, page, raw, live=name in LIVE)
            size = trim_and_save(raw, IMAGES / f"{name}.png", crop)
            print(f"{name}: docs/images/{name}.png {size[0]}x{size[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

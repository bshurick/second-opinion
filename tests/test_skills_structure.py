"""Structure tests for the plugin finance skills.

From the repository root:

    python -m pytest tests -q
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from second_opinion.summary_card import FORBIDDEN_VERB_RE

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = PLUGIN_ROOT / "skills"
PLUGIN_JSON = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"

SKILL_NAMES = [
    "valuation",
    "portfolio-analysis",
    "trading",
    "market-analysis",
    "personal-finance",
    "connect",
    "dividend-income",
    "statement-import",
    "trade-review",
    "options",
    "real-estate",
    "financial-education",
    "tax-aware",
    "portfolio-plan",
    "retirement",
    "risk-analysis",
    "fundamental-research",
    "trade-journal",
    "watchlist",
    "spending",
    "fixed-income",
    "stock-screener",
]

TRADING_PROTOCOL_SKILLS = {"trading"}

# Every references/*.md file, registered so each one is checked for a link from its SKILL.md and a TOC.
REFERENCE_FILES = [
    "valuation/references/dcf-methods.md",
    "valuation/references/value-investing.md",
    "valuation/references/deep-roles.md",
    "stock-screener/references/picker-roles.md",
    "stock-screener/references/primary-sources.md",
    "stock-screener/references/picker-flags.md",
    "portfolio-analysis/references/portfolio-research.md",
    "portfolio-analysis/references/deep-review-roles.md",
    "real-estate/references/deep-roles.md",
    "trade-review/references/deep-roles.md",
    "tax-aware/references/deep-roles.md",
    "portfolio-analysis/references/how-figures-are-built.md",
    "portfolio-analysis/references/what-this-means-for-you.md",
    "trading/references/momentum-research.md",
    "market-analysis/references/positioning-research.md",
    "financial-education/references/curriculum.md",
    "personal-finance/references/account-rules.md",
    "fundamental-research/references/due-diligence.md",
    "fixed-income/references/bond-math.md",
    "fixed-income/references/treasuries.md",
    "portfolio-plan/references/research.md",
]

# FORBIDDEN_VERB_RE: the verbs the compliance block bans for financial actions. A reference file is
# prose the model reads and paraphrases back to the user, so it is the same surface as script output
# and gets the same net.

# Which registered references the net is enforced over, by skill.
#
# Scoped, not global, and deliberately so. The other six registered references predate this guard
# and between them carry 19 occurrences -- almost all of them methodological ("the DCF-derived
# price should be treated as a range"), none of them reviewed against this rule. Parametrising the
# net over all eight would either fail the suite or ship a 19-line bless-list that reads as
# coverage while blessing prose nobody checked. Widening it is a real piece of work (read all 19,
# reword or justify each) and belongs in its own change, not in a fix wave.
#
# There is no allowance list here, and that is the point: fixed-income's references are clean of
# all four verbs outright, including in safe negations. `treasuries.md` used to end the phantom-
# income section with "not a view on where anyone SHOULD hold one" -- a true negation, and still
# the banned word in a sentence about holding an instrument. It was reworded rather than
# allowlisted, so the net can stay absolute and needs no judgement call at the boundary.
VERB_GUARDED_REFERENCE_SKILLS = ("fixed-income", "portfolio-plan")
GUARDED_REFERENCES = [
    rel for rel in REFERENCE_FILES if rel.split("/")[0] in VERB_GUARDED_REFERENCE_SKILLS
]

MAX_SKILL_BODY_LINES = 500
TOC_REQUIRED_OVER_LINES = 100
TOC_HEADING = "## Contents"


def _skill_md_path(name: str) -> Path:
    return SKILLS_ROOT / name / "SKILL.md"


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    assert text.startswith("---\n"), "SKILL.md must start with a frontmatter block"
    end = text.index("\n---", 4)
    frontmatter_raw = text[4:end]
    body = text[end + 4 :].lstrip("\n")
    frontmatter: dict[str, str] = {}
    for line in frontmatter_raw.splitlines():
        if not line.strip():
            continue
        key, _, value = line.partition(":")
        frontmatter[key.strip()] = value.strip()
    return frontmatter, body


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_skill_md_exists(skill_name: str) -> None:
    assert _skill_md_path(skill_name).is_file(), f"missing SKILL.md for {skill_name}"


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_frontmatter_has_name_and_description_no_allowed_tools(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    frontmatter, _ = _parse_frontmatter(text)
    assert frontmatter.get("name"), f"{skill_name}: frontmatter missing name"
    assert frontmatter.get("description"), f"{skill_name}: frontmatter missing description"
    assert "allowed-tools" not in frontmatter, f"{skill_name}: allowed-tools must be dropped"


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_body_contains_compliance_rule(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert "Never provide buy, sell, or hold recommendations" in text, (
        f"{skill_name}: missing compliance rule text"
    )


@pytest.mark.parametrize("skill_name", sorted(TRADING_PROTOCOL_SKILLS))
def test_trading_and_portfolio_skills_require_confirm(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert "--confirm" in text, f"{skill_name}: must document the --confirm requirement"


def test_plugin_json_exists() -> None:
    assert PLUGIN_JSON.is_file(), f"missing plugin.json at {PLUGIN_JSON}"


def test_plugin_json_parses() -> None:
    text = PLUGIN_JSON.read_text()
    data = json.loads(text)
    assert isinstance(data, dict), "plugin.json must contain a JSON object"


def test_plugin_json_has_required_fields() -> None:
    data = json.loads(PLUGIN_JSON.read_text())
    assert "name" in data, "plugin.json missing 'name'"
    assert "version" in data, "plugin.json missing 'version'"
    assert data.get("name") == "second-opinion", "plugin.json name must be 'second-opinion'"


@pytest.mark.parametrize("rel_plugin", GUARDED_REFERENCES)
def test_guarded_reference_file_uses_no_forbidden_verb(rel_plugin: str) -> None:
    """No "recommend"/"advise"/"should"/"suggest" anywhere in a guarded reference file.

    Final-review M-6: `treasuries.md` shipped 164 lines of user-visible prose with no automated
    guard of any kind, while the script output beside it carries a full-text verb net. Prose the
    model is told to read before answering is the same surface as a string the script prints, and
    it was the only one of the two nothing checked.
    """
    path = SKILLS_ROOT / rel_plugin
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        hit = FORBIDDEN_VERB_RE.search(line)
        assert hit is None, (
            f"{path.relative_to(PLUGIN_ROOT)}:{lineno} uses the forbidden verb "
            f"{hit.group(0)!r} -- reword it; the net has no allowance list, "
            f"not even for negations. Line: {line.strip()!r}"
        )


def test_verb_guard_covers_every_reference_of_every_guarded_skill() -> None:
    """A new fixed-income reference cannot join the tree outside the net.

    GUARDED_REFERENCES is derived from REFERENCE_FILES, and
    test_every_plugin_reference_file_is_registered already forces every reference file into that
    list, so this only has to confirm the guarded skills actually contribute files -- an empty
    parametrisation would make the test above vacuously green.
    """
    for skill in VERB_GUARDED_REFERENCE_SKILLS:
        on_disk = sorted(p.name for p in (SKILLS_ROOT / skill / "references").glob("*.md"))
        guarded = sorted(rel.split("/")[-1] for rel in GUARDED_REFERENCES if rel.startswith(skill))
        assert on_disk and on_disk == guarded, f"{skill}: {on_disk} guarded as {guarded}"


def test_every_plugin_reference_file_is_registered() -> None:
    """A new references/*.md without a REFERENCE_FILES entry would silently skip the link and TOC checks."""
    found = sorted(str(p.relative_to(SKILLS_ROOT)) for p in SKILLS_ROOT.glob("*/references/*.md"))
    registered = sorted(REFERENCE_FILES)
    assert found == registered, f"unregistered reference files: {set(found) - set(registered)}"


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_skill_md_body_under_500_lines(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    n = len(body.splitlines())
    assert n < MAX_SKILL_BODY_LINES, f"{skill_name}: body is {n} lines (limit {MAX_SKILL_BODY_LINES})"


@pytest.mark.parametrize("rel_plugin", REFERENCE_FILES)
def test_reference_file_linked_from_skill_md(rel_plugin: str) -> None:
    ref = SKILLS_ROOT / rel_plugin
    _, body = _parse_frontmatter((ref.parent.parent / "SKILL.md").read_text())
    assert f"references/{ref.name}" in body, (
        f"{ref.parent.parent.name}: SKILL.md does not link references/{ref.name}"
    )


@pytest.mark.parametrize("rel_plugin", REFERENCE_FILES)
def test_long_reference_file_has_table_of_contents(rel_plugin: str) -> None:
    lines = (SKILLS_ROOT / rel_plugin).read_text().splitlines()
    if len(lines) <= TOC_REQUIRED_OVER_LINES:
        return
    assert TOC_HEADING in lines[:40], f"{rel_plugin}: missing '{TOC_HEADING}' in the first 40 lines"
    toc_start = lines.index(TOC_HEADING)
    heading_indices = [i for i in range(toc_start + 1, len(lines)) if lines[i].startswith("## ")]
    assert heading_indices, f"{rel_plugin}: no '## ' section heading follows the TOC"
    toc_end = heading_indices[0]
    toc_entries = {ln[len("- ") :].strip() for ln in lines[toc_start:toc_end] if ln.startswith("- ")}
    for heading in (ln[3:].strip() for ln in lines[toc_end:] if ln.startswith("## ")):
        assert heading in toc_entries, f"{rel_plugin}: TOC is missing section {heading!r}"


INVOCATION = '"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/'

SAFETY_RULES = [
    "Never run a script with `--confirm` until the preview output has been shown in the chat and the user has explicitly said yes in their own message.",
    "A confirmation covers only the orders in the block it answers: `confirm` places all of them, `yes SYMBOL` one. A new or changed order needs its own preview and block.",
    "Check the account's `supports_trading` flag from `accounts.py` before previewing.",
    "If the account is cash or unknown, warn when the order size exceeds the balance script's `cash` figure, and never infer margin from buying power.",
    "Do not place an order when `place-order.py` returned exit 3, 4, 5, or 6. Show the error and stop.",
]

RESEARCH_DATING_SKILLS = {"market-analysis", "trading", "valuation", "trade-review", "portfolio-analysis"}

# The dating protocol for web-sourced news, pinned verbatim: search snippets blend years, and an
# undated analyst note once got presented as the cause of a move that happened a year later.
RESEARCH_DATING_RULES = [
    "Search-result snippets blend years; the dateline on the article is the date.",
    "A hit that matches the month and day but not the year is a different year's event: leave it out, or label it \"background (DATE)\".",
    "A cause offered for a price move is dated inside the move window.",
    "no dated catalyst found for WINDOW",
]


@pytest.mark.parametrize("skill_name", sorted(RESEARCH_DATING_SKILLS))
def test_news_skills_carry_the_research_dating_block(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert "<research_dating>" in text and "</research_dating>" in text, f"{skill_name}: missing <research_dating> block"
    for rule in RESEARCH_DATING_RULES:
        assert rule in text, f"{skill_name}: missing research-dating rule: {rule}"


# Cash-account settlement discipline, pinned so the
# plugin cannot silently lose it again.
SETTLEMENT_RULES = [
    "Trust this field — it is DECLARED, not detected",
    "do NOT conclude \"margin\" because buying power exceeds cash",
    "**Freeriding** — buying a security and then paying for it with proceeds from selling that same security.",
    "**Good faith violation**",
    "**Cash liquidation violation**",
    "sell first and let the proceeds settle (T+1) before buying",
    "Do not refuse the trade",
]


def test_trading_carries_settlement_rules() -> None:
    text = _skill_md_path("trading").read_text()
    assert "Settlement rules" in text, "trading: missing settlement rules section"
    for rule in SETTLEMENT_RULES:
        assert rule in text, f"trading: missing settlement rule: {rule}"


GATE_STEP = "Only when the trade-journal skill is installed (it is an optional extra): running the trading skill's `gate.py <symbol> <BUY|SELL> <qty> [--limit X]` and showing its `decision` and `reasons`."


@pytest.mark.parametrize("skill_name", sorted(TRADING_PROTOCOL_SKILLS))
def test_trading_protocol_starts_with_the_discipline_gate(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert GATE_STEP in text, f"{skill_name}: trading protocol is missing the gate step"
    assert text.index(GATE_STEP) < text.index("Running the trading skill's `preview-order.py"), f"{skill_name}: the gate step must come before preview"


FORBIDDEN_TERMS = ["Cognito", "refresh token", "/api/v1/brokerage"]


def _all_python_scripts() -> list[Path]:
    return sorted(SKILLS_ROOT.glob("*/scripts/*.py"))


@pytest.mark.parametrize("script", _all_python_scripts(), ids=lambda p: str(p.relative_to(SKILLS_ROOT)))
def test_python_script_contract(script: Path) -> None:
    text = script.read_text()
    assert text.lstrip().startswith(('"""', '#!/usr/bin/env python3')), f"{script}: missing shebang/docstring"
    doc_start = text.index('"""')
    doc = text[doc_start + 3 : text.index('"""', doc_start + 3)]
    assert doc.lstrip().startswith("Usage:") or "stdin" in doc, f"{script}: docstring must start with Usage: or describe stdin"
    assert 'if __name__ == "__main__":' in text, f"{script}: missing main guard"
    assert script.stat().st_mode & stat.S_IXUSR, f"{script} is not executable"
    assert subprocess.run([sys.executable, "-m", "py_compile", str(script)], capture_output=True).returncode == 0


SCRIPTLESS_SKILLS: set[str] = set()


@pytest.mark.parametrize("skill_name", [n for n in SKILL_NAMES if n not in SCRIPTLESS_SKILLS])
def test_skill_md_uses_invocation_contract(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert INVOCATION + skill_name + "/scripts/" in text, f"{skill_name}: must invoke scripts via the SNAPTRADE_PY contract"


@pytest.mark.parametrize("skill_name", sorted(TRADING_PROTOCOL_SKILLS))
def test_safety_rules_verbatim(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    for rule in SAFETY_RULES:
        assert rule in text, f"{skill_name}: missing safety rule: {rule}"


# Writing standards, pinned verbatim in every SKILL.md and every subagent role file. A deep
# valuation named its central scenario "slower comps" and never said comps meant
# comparable-store sales; free-form deep pages had no rule against undefined shorthand.
WRITING_RULES = [
    'Spell out every acronym and shorthand at its first use, as in "comparable-store sales (comps)".',
    "A label is a first use: a scenario name, headline or column header uses the plain words or defines its shorthand.",
    'Cut adjectives and adverbs that carry no fact. A word like "sharp" or "severe" stays only beside the number that shows it.',
    "Use the active voice: name who did what.",
    "Keep sentences short, one idea each, under about 25 words.",
    "Give every bulleted or numbered list a heading or lead-in that says what it lists. Otherwise write the items as prose, or as a table with column or row headers when they share fields.",
    'Lead with the answer. The first sentence gives the result or answers the question asked; the reasons and the detail follow. Each paragraph opens with its point.',
    'Put a figure, a date or a source where a vague word would go. "Often", "soon", "many" and "significant" say nothing until a number stands beside them, as in "in 7 of the last 10 years".',
    'State a doubt once, where it applies, and say what causes it. Write the rest plainly. Give each side the weight its evidence has, and never pad the weaker side to make the two look even.',
    'Cut every sentence the reader would not miss: an opening that announces what the reply will do, a closing that repeats it, a restatement of the sentence before, and a claim that something matters with no reason given.',
    'Say what is, in plain words: "the data is inconclusive", not "the data does not conclusively show"; "use", not "utilize". Drop build-ups such as "not just X but Y", and keep a series of items in one sentence.',
]
ROLE_FILES = sorted(
    str(p.relative_to(SKILLS_ROOT)) for p in SKILLS_ROOT.glob("*/references/*.md") if "Return to the " in p.read_text()
)


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_writing_rules_verbatim(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert "**Writing** (every reply, page and saved file):" in text, f"{skill_name}: missing the Writing block"
    for rule in WRITING_RULES:
        assert rule in text, f"{skill_name}: missing writing rule: {rule}"


@pytest.mark.parametrize("rel", ROLE_FILES)
def test_role_files_carry_writing_rules(rel: str) -> None:
    text = (SKILLS_ROOT / rel).read_text()
    for rule in WRITING_RULES:
        assert rule in text, f"{rel}: missing writing rule: {rule}"


# Every skill that waits on a user's yes before a --confirm run. A confirmation asked in an
# ordinary sentence mid-reply was missed in real use, so each one ends the reply with the same
# call-to-action block.
CONFIRMATION_SKILLS = ["connect", "get-started", "trading"]
CONFIRMATION_HEADING = "### ⚠️ ACTION NEEDED"


@pytest.mark.parametrize("skill_name", CONFIRMATION_SKILLS)
def test_confirmations_use_the_call_to_action_block(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    assert CONFIRMATION_HEADING in text, f"{skill_name}: confirmation prompts need the '{CONFIRMATION_HEADING}' block"
    assert "last thing in the reply" in text, f"{skill_name}: the confirmation block must close the reply"


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_no_hosted_app_infrastructure_references(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    for term in FORBIDDEN_TERMS:
        assert term not in text, f"{skill_name}: still references {term!r}"
    # a shell script by name (".sh" ending a word); a dotted settings key such as taxes.short_term_rate is fine
    assert not re.search(r"\.sh\b", text), f"{skill_name}: still references a .sh script"


def test_no_shell_wrapper_scripts() -> None:
    assert not list(SKILLS_ROOT.glob("*/scripts/*.sh")), "shell wrappers must be removed"


MAX_DESCRIPTION_CHARS = 260


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_description_fits_the_routing_budget(skill_name: str) -> None:
    """Every description is always in context; short ones keep the skill listing under budget."""
    frontmatter, _ = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    n = len(frontmatter["description"])
    assert n <= MAX_DESCRIPTION_CHARS, f"{skill_name}: description is {n} chars (limit {MAX_DESCRIPTION_CHARS})"


CATALOG = PLUGIN_ROOT / "skills.json"
ALWAYS_INSTALLED_SKILLS = {"get-started"}


def _catalog() -> list[dict]:
    return json.loads(CATALOG.read_text())["skills"]


def test_catalog_exists_and_parses() -> None:
    assert CATALOG.is_file(), "missing skills.json catalog"
    assert isinstance(_catalog(), list)


def test_catalog_names_match_skill_directories() -> None:
    on_disk = sorted(p.name for p in SKILLS_ROOT.iterdir() if (p / "SKILL.md").is_file())
    on_disk = [n for n in on_disk if n not in ALWAYS_INSTALLED_SKILLS]
    listed = sorted(s["name"] for s in _catalog())
    assert listed == on_disk, f"catalog/disk mismatch: {set(listed) ^ set(on_disk)}"


def test_catalog_entries_are_well_formed() -> None:
    names = {s["name"] for s in _catalog()}
    for s in _catalog():
        assert s["family"], f"{s['name']}: empty family"
        assert set(s["requires"]) <= {"brokerage", "edgar"}, f"{s['name']}: bad requires {s['requires']}"
        for dep in s["depends_on"]:
            assert dep in names, f"{s['name']} depends on unknown skill {dep}"
            assert dep != s["name"], f"{s['name']} depends on itself"


def test_catalog_brokerage_flag_matches_router_imports() -> None:
    """A skill hard-requires the brokerage Hub iff the catalog says so.

    ``router.load(`` raises when nothing is configured, so a script calling it
    cannot run without brokerage credentials. A script that only imports
    ``router`` for ``router.try_load()`` (best-effort, degrades to Yahoo) does
    not make its skill brokerage-backed.
    """
    for s in _catalog():
        scripts = list((SKILLS_ROOT / s["name"] / "scripts").glob("*.py"))
        requires_router = any("router.load(" in p.read_text() for p in scripts)
        assert requires_router == ("brokerage" in s["requires"]), (
            f"{s['name']}: catalog requires={s['requires']} but router.load( use is {requires_router}"
        )


SETUP_SKILL = SKILLS_ROOT / "get-started" / "SKILL.md"


def test_setup_skill_frontmatter_and_no_secrets_rule() -> None:
    assert SETUP_SKILL.is_file(), "missing skills/get-started/SKILL.md"
    frontmatter, body = _parse_frontmatter(SETUP_SKILL.read_text())
    assert frontmatter.get("name") == "get-started"
    assert frontmatter.get("description") and len(frontmatter["description"]) <= MAX_DESCRIPTION_CHARS
    assert "allowed-tools" not in frontmatter
    assert "install.js" in body and "--json" in body
    assert "install.py" not in body
    assert "never" in body.lower() and "secret" in body.lower(), "get-started skill must forbid secrets in chat"


def test_install_script_is_a_self_contained_node_bundle() -> None:
    """install.js is generated from installer/src and must run with nothing but Node."""
    path = PLUGIN_ROOT / "install.js"
    assert path.is_file() and os.access(path, os.X_OK)
    text = path.read_text()
    head = text.splitlines()[:6]
    assert head[0] == "#!/usr/bin/env node"
    assert any("GENERATED FILE" in line for line in head)
    # A bundle imports only Node built-ins; a bare package import means the build was not bundled.
    imports = re.findall(r'^import\s+(?:[^;]*?\bfrom\s+)?"([^"]+)"', text, re.MULTILINE)
    bare = {m for m in imports if not m.startswith("node:")}
    assert not bare, f"install.js must be self-contained: found imports of {sorted(bare)}"
    assert not (PLUGIN_ROOT / "install.py").exists(), "install.py was replaced by install.js"


def test_installer_bundle_carries_the_package_version() -> None:
    pkg = json.loads((PLUGIN_ROOT / "installer" / "package.json").read_text())
    assert pkg["version"] in (PLUGIN_ROOT / "install.js").read_text()


def test_debt_tracker_flags_are_documented_in_skill_md() -> None:
    """Every debtpicture.py FLAG_ORDER name must be explained in plain words in SKILL.md,
    so a new flag can't ship without being documented for the model that reads them."""
    import importlib.util

    script_path = SKILLS_ROOT / "personal-finance" / "scripts" / "debtpicture.py"
    spec = importlib.util.spec_from_file_location("debtpicture_flag_check", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    flags = module.FLAG_ORDER
    assert flags, "debtpicture.py FLAG_ORDER is empty"

    plugin_text = _skill_md_path("personal-finance").read_text()
    for flag in flags:
        assert flag in plugin_text, f"personal-finance: SKILL.md is missing flag {flag!r}"


def test_order_protocols_run_the_gate_only_with_the_journal_extra() -> None:
    for name in ("trading",):
        lines = (SKILLS_ROOT / name / "SKILL.md").read_text().splitlines()
        step = next(line for line in lines if "gate.py <symbol>" in line and line.lstrip().startswith("1."))
        assert "trade-journal" in step and "installed" in step and "SKIP" in step, name
    for rule in (SKILLS_ROOT / "trade-journal" / "SKILL.md", SKILLS_ROOT / "financial-education" / "SKILL.md", PLUGIN_ROOT / "hooks" / "follow-ups.md"):
        text = rule.read_text()
        assert "optional extra" in text and "turn off" in text, rule
    setup = SETUP_SKILL.read_text()
    assert "--extras" in setup and "follow_ups" in setup and "twenty-one" not in setup


# ---------------------------------------------------------------------------
# One layout for every skill (docs/skill-style.md): background, then what to do, in order.
# ---------------------------------------------------------------------------

ALL_SKILLS = SKILL_NAMES + ["get-started"]
SECTION_ORDER = ["## Background", "## Scripts", "## Steps", "## Reply format", "## Rules"]
MAX_PROSE_LINE = 400
ALLOWED_TAGS = {"<research_dating>", "</research_dating>"}


def _prose_lines(body: str) -> list[tuple[int, str]]:
    """(line number, line) for every line outside a code fence that is not a table row."""
    out, fenced = [], False
    for n, line in enumerate(body.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced and not line.lstrip().startswith("|"):
            out.append((n, line))
    return out


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_sections_run_from_background_to_rules(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    headings = [line for _, line in _prose_lines(body) if line.startswith("## ")]
    unknown = [h for h in headings if h not in SECTION_ORDER]
    assert not unknown, f"{skill_name}: only {SECTION_ORDER} are allowed at level 2, found {unknown}"
    assert headings == [h for h in SECTION_ORDER if h in headings], f"{skill_name}: sections out of order or repeated: {headings}"
    assert "## Steps" in headings and headings[-1] == "## Rules", f"{skill_name}: needs ## Steps, and ## Rules last"
    assert body.strip() and not body.lstrip().startswith("#"), f"{skill_name}: open with a plain sentence saying what the skill does"


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_no_wall_of_text(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    long = [(n, len(line)) for n, line in _prose_lines(body) if len(line) > MAX_PROSE_LINE]
    assert not long, f"{skill_name}: lines over {MAX_PROSE_LINE} characters (line, length): {long}; split into bullets, steps or a table"


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_no_section_tags(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    tags = [line.strip() for _, line in _prose_lines(body) if re.fullmatch(r"</?[a-z_]+>", line.strip())]
    assert set(tags) <= ALLOWED_TAGS, f"{skill_name}: use the standard headings, not tags: {sorted(set(tags) - ALLOWED_TAGS)}"


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_commands_are_in_bash_fences(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    loose = [n for n, line in _prose_lines(body) if line.lstrip().startswith('"${SNAPTRADE_PY')]
    assert not loose, f"{skill_name}: commands outside a fenced block at lines {loose}"


@pytest.mark.parametrize("skill_name", SKILL_NAMES)
def test_compliance_bullets_sit_in_rules(skill_name: str) -> None:
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    assert body.index("## Rules") < body.index("Never provide buy, sell, or hold recommendations"), f"{skill_name}: the compliance bullets belong under ## Rules"


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_description_says_what_and_when_in_the_third_person(skill_name: str) -> None:
    frontmatter, _ = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    description = frontmatter["description"]
    assert "Use when" in description, f"{skill_name}: description must say when to use the skill ('Use when ...')"
    assert ": " not in description, f"{skill_name}: a colon followed by a space breaks strict YAML"
    assert len(description) <= MAX_DESCRIPTION_CHARS, f"{skill_name}: description is {len(description)} characters"
    assert not re.match(r"(I|You|We)\b", description), f"{skill_name}: write the description in the third person"


@pytest.mark.parametrize("skill", ["market-analysis", "portfolio-analysis"])
def test_summary_skills_require_the_card(skill: str) -> None:
    body = _skill_md_path(skill).read_text()
    assert "--summary" in body and "What to look into" in body and "this run's script output" in body


def test_market_skill_guards_holdings_on_the_page() -> None:
    body = _skill_md_path("market-analysis").read_text()
    assert "brief.py --no-headlines" in body and "get_artifact" in body and "for_you_dropped" in body


def test_no_skill_names_retired_files():
    for skill in SKILLS_ROOT.glob("*/SKILL.md"):
        text = skill.read_text()
        assert "targets.json" not in text and "core-satellite.json" not in text, skill


def test_deep_skills_name_the_depth_rule():
    from second_opinion import settings

    for name in settings.DEEP_PATHS:
        assert "the session's depth rule" in _skill_md_path(name).read_text(), name


REVIEW_SKILLS = ("portfolio-analysis", "real-estate", "tax-aware", "trade-review")


def test_deep_reviews_run_on_request_only():
    for name in REVIEW_SKILLS:
        text = _skill_md_path(name).read_text()
        assert "a deep review is available" not in text, name
        assert "depth rule makes the deep review the default" not in text, name
        assert "say a new deep review would" not in text, name
        assert "none has been run: offer one" not in text, name
        assert "Run this only when the person asks for a deep review by name." in text, name
        assert "give `rerun_reasons` as what changed since the review. Add nothing about a new review." in text, name
        assert "subagents" in text, name
    for name in ("tax-aware", "trade-review"):
        assert "say so in one line with the run's size, and ask once before starting" in _skill_md_path(name).read_text(), name


def test_no_example_prompt_runs_a_deep_review():
    text = (PLUGIN_ROOT / "docs" / "examples.md").read_text()
    assert "deep review" not in text.lower() and "deep tax review" not in text.lower()


def test_no_two_modes_tables_remain():
    for skill in SKILLS_ROOT.glob("*/SKILL.md"):
        assert "### Two modes" not in skill.read_text(), skill


def test_light_paths_carry_the_standard_depth_condition():
    for skill in SKILLS_ROOT.glob("*/SKILL.md"):
        for line in skill.read_text().splitlines():
            if "save-light" in line or line.startswith("**Quick"):
                assert "standard depth" in line.lower(), f"{skill}: {line}"


def test_no_skill_names_retired_skills():
    retired = re.compile(r"core-satellite(?!\.json)|skills/rebalancing|rebalancing skill|\brun\.py\b"
                         r"|skills/(setup|onboarding)/|\b(setup|onboarding) skill\b|\bsetup's\b|\bonboarding's\b"
                         r"|portfolio-snapshot(?![.]html)|debt-tracker(?![.](json|html))")
    for skill in SKILLS_ROOT.glob("*/SKILL.md"):
        for line in skill.read_text().splitlines():
            assert not retired.search(line), f"{skill}: {line}"


def test_no_skill_text_asks_for_decision_needed() -> None:
    """Unset decisions run on a stated default (STANDING_DEFAULT); no skill stops to ask for them."""
    root = Path(__file__).resolve().parents[1] / "skills"
    offenders = [str(p.relative_to(root)) for p in root.glob("*/SKILL.md") if "DECISION_NEEDED" in p.read_text()]
    assert offenders == []
    plan = (root / "portfolio-plan" / "SKILL.md").read_text()
    assert "STANDING_DEFAULT" in plan


def test_check_in_and_arrival_rows() -> None:
    root = Path(__file__).resolve().parents[1] / "skills"
    snapshot = (root / "portfolio-analysis" / "SKILL.md").read_text()
    assert '**"Check in"' in snapshot and "plan.py status" in snapshot and "arrivals" in snapshot
    plan = (root / "portfolio-plan" / "SKILL.md").read_text().lower()
    assert '"put the new cash to work"' in plan and '"my rsus vested"' in plan and "sell_on_arrival" in plan
    assert "plan's trade list" in (root / "trading" / "SKILL.md").read_text()


def test_get_started_asks_every_setup_question_in_one_form() -> None:
    """The first run used to ask one question a message, skipped depth, and asked about employer
    stock without saying what either answer did. It is one form, and each choice states its effect."""
    text = (SKILLS_ROOT / "get-started" / "SKILL.md").read_text()
    assert "Ask every open question in one form" in text and "Never ask them one message at a time." in text
    assert "AskUserQuestion" in text and "one message as a numbered list" in text
    for part in ("1. Check", "2. Keys", "3. Connect", "4. The form", "5. The guide"):
        assert f"| {part} |" in text, part
    table = text[text.index("**The questions**"):text.index("**When a profile already exists**")]
    for tab in ("Accounts", "Depth", "Approach", "Horizon", "Employer stock", "Stock picks", "Cash reserve", "Short-term gains"):
        assert f"| {tab} |" in table, tab
    for saved in ("settings.py set depth standard", "profile.py set approach", "profile.py set horizon", "roles.py --accept",
                  "plan.sleeves.EMPLOYER.members", "plan.sleeves.EMPLOYER.policy", "plan.sleeves.PICKS.target",
                  "plan.cash_reserve", "taxes.short_term_gain_policy"):
        assert saved in table, saved
    # depth states what each choice costs; the employer question says what each answer does
    assert "research subagents" in table and "review" not in table[table.index("| Depth |"):table.index("| Approach |")]
    for choice in ("**Yes, sold when they arrive**", "**Yes, kept**", "**No**"):
        assert choice in table, choice
    assert "Do you hold your employer's stock?" not in text
    # the fields the form leaves alone
    assert "are never asked" in table
    for field in ("risk_appetite", "experience", "goals", "pre_trade_check", "trades_actively", "uses_options"):
        assert f"profile.py set {field}" not in text, field
    assert "configure.py keys" in text


def test_get_started_ends_with_a_guide() -> None:
    text = (SKILLS_ROOT / "get-started" / "SKILL.md").read_text()
    guide = text[text.index("**The guide**"):]
    assert "Common requests" in guide and "| To | Say | Or type |" in guide
    for command in re.findall(r"`/second-opinion:([a-z-]+)`", guide):
        assert (SKILLS_ROOT / command / "SKILL.md").is_file(), command
    assert len(set(re.findall(r"`/second-opinion:([a-z-]+)`", guide))) >= 6


def test_orders_have_one_owner() -> None:
    owners = [p.parent.name for p in SKILLS_ROOT.glob("*/SKILL.md") if "NEVER place an order without" in p.read_text()]
    assert owners == ["trading"]
    frontmatter, _ = _parse_frontmatter((SKILLS_ROOT / "portfolio-analysis" / "SKILL.md").read_text())
    assert "order" not in frontmatter["description"].lower()
    for p in SKILLS_ROOT.glob("*/SKILL.md"):
        text = p.read_text()
        assert "portfolio-analysis's order" not in text and "portfolio-analysis's preview" not in text, p
    trading = (SKILLS_ROOT / "trading" / "SKILL.md").read_text()
    for part in ("supports_trading", "floor(dollar_amount / price)", "### ⚠️ ACTION NEEDED", "cash account", "plan's trade list"):
        assert part in trading, part


# A session on another provider's model has no Artifact tool. Skills used to drop straight to
# markdown there; the order is the published page, then a saved HTML page, then markdown.
LOCAL_PAGE_RULES = [
    '- **No Artifact tool.** When the session has no Artifact tool, still render the page and skip only the publish step. Then run `"${SNAPTRADE_PY:-python3}" "${CLAUDE_PLUGIN_ROOT}/skills/get-started/scripts/local_page.py" --in PAGE.html` on the rendered file. It saves a standalone copy and opens it in the browser.',
    "- After `local_page.py`, reply with the page format and give its `path` where the artifact link goes. Write the markdown fallback only when no page was rendered or `local_page.py` exits non-zero.",
]
PAGE_SKILLS = sorted(n for n in SKILL_NAMES if "Artifact tool" in _skill_md_path(n).read_text())


def test_page_skills_are_found() -> None:
    assert len(PAGE_SKILLS) >= 15 and "portfolio-analysis" in PAGE_SKILLS


@pytest.mark.parametrize("skill_name", PAGE_SKILLS)
def test_page_skills_save_a_local_page_before_markdown(skill_name: str) -> None:
    text = _skill_md_path(skill_name).read_text()
    for rule in LOCAL_PAGE_RULES:
        assert rule in text, f"{skill_name}: missing the no-Artifact-tool rule: {rule[:60]}"
    assert not re.search(r"Artifact tool is (not available|unavailable)[^.]*(reply with|use) the [^.]*markdown", text), (
        f"{skill_name}: a step still sends a session without the Artifact tool straight to markdown"
    )
    assert (SKILLS_ROOT / "get-started" / "scripts" / "local_page.py").is_file()


# Search on exception: the briefs ask for zero searches and make an exception name its belief.
SEARCH_ON_EXCEPTION = [
    "**Start at zero.**",
    "an unresolved external belief that can change the model or the value",
    "whether the result changed the ledger or the model",
    "a direct fetch of a primary source",
]


def test_the_deep_roles_start_from_the_pack_not_from_searches() -> None:
    text = (SKILLS_ROOT / "valuation" / "references" / "deep-roles.md").read_text()
    for rule in SEARCH_ON_EXCEPTION[:3]:
        assert rule.lower() in text.lower(), f"deep-roles.md: missing the search rule: {rule}"


def test_the_quick_reader_starts_at_zero_searches() -> None:
    text = (SKILLS_ROOT / "stock-screener" / "references" / "picker-roles.md").read_text()
    assert "Start at zero" in text and "canonical industry artifact" in text
    assert "0, or 1 per company for an unresolved external belief" in text


@pytest.mark.parametrize("skill_name", ALL_SKILLS)
def test_page_skills_deliver_through_show(skill_name: str) -> None:
    """Every page a skill publishes goes through the live app first: each publish step names the
    "Show the page" rule, and the skill states that rule with the `show` command."""
    _, body = _parse_frontmatter(_skill_md_path(skill_name).read_text())
    steps = [line for line in body.splitlines() if ("Artifact tool: icon" in line or "Artifact tool (icon" in line)
             and "`static`:" not in line]   # a static-mode branch of a skill's own live flow
    if not steps or skill_name in ("market-analysis",):   # market keeps its own live flow through `ensure`
        return
    assert all("Show the page" in line for line in steps), [s[:90] for s in steps if "Show the page" not in s]
    assert "- **Show the page.**" in body and "live_server.py show --page" in body


SAVED_LINKS = {  # steps that store a page link, which must outlive the local live app
    "stock-screener": "Keep each finalist's https page link",
    "portfolio-analysis": "review_store.py save --in", "real-estate": "case_store.py save --in",
    "tax-aware": "plan_store.py save --in", "trade-review": "decision_store.py save --in",
    "valuation": "save the baseline: `picks.py save-deep",
}


def _saved_link_lines(text: str, marker: str) -> list[str]:
    return [ln for ln in text.splitlines() if marker in ln and ln.lstrip()[:1] in "-0123456789"]


@pytest.mark.parametrize("skill", sorted(SAVED_LINKS))
def test_saved_page_links_come_from_the_artifact_tool(skill: str) -> None:
    """A live link ends when the app stops; a saved link is the published artifact's."""
    lines = _saved_link_lines((SKILLS_ROOT / skill / "SKILL.md").read_text(encoding="utf-8"), SAVED_LINKS[skill])
    assert lines and all("Artifact tool" in ln for ln in lines), lines

"""Contrast check and static checks of the web UI in public/ (AC20).

The behaviour of the screens (rendering against a real API, focus, overflow, console errors) is
exercised in a browser, not here. What can be asserted without one lives in this file: colour
pairs, the one-colour-source rule, text that must match the config, no markup built from strings,
example questions that really exist in the eval set, and the JS stemmer agreeing with the Python
one.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from citebase.config import QUESTIONS_PATH, ROLES
from citebase.retrieval.tokenize import stem

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
CSS = PUBLIC / "app.css"
FOOTER_TEXT = "Portfolio project by Hasnat Ahmed \u00b7 synthetic data \u00b7 source on GitHub"
SCRIPT = ROOT / "scripts" / "check_contrast.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_contrast", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_contrast"] = module
    spec.loader.exec_module(module)
    return module


cc = _load_script()


def css_text() -> str:
    return CSS.read_text(encoding="utf-8")


# ------------------------------------------------------------------ contrast
def test_every_colour_pair_in_the_stylesheet_passes() -> None:
    rows = cc.check_css(css_text())
    bad = [f"{r.what}: {r.ratio} {r.note}" for r in cc.failures(rows)]
    assert not bad, bad
    kinds = {r.kind for r in rows}
    assert {"design", "extra", "palette", "rule-text", "rule-border"} <= kinds


def test_stated_ratios_are_the_computed_ones() -> None:
    notes = [r.note for r in cc.check_css(css_text()) if r.kind == "design" and r.note]
    assert not notes, notes


def test_script_exit_code_is_zero_on_the_real_stylesheet() -> None:
    assert cc.main(["--css", str(CSS), "-q"]) == 0


def test_known_ratios() -> None:
    assert cc.ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert cc.ratio("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert round(cc.ratio("#12202B", "#F4F7F8"), 1) == 15.4


def test_a_low_contrast_colour_fails() -> None:
    weak = re.sub(r"--muted:\s*#[0-9A-Fa-f]{6}", "--muted: #9AA7B3", css_text())
    failed = cc.failures(cc.check_css(weak))
    assert any("muted" in r.what for r in failed)


def test_a_changed_palette_value_fails() -> None:
    changed = re.sub(r"--accent:\s*#0B5C7A", "--accent: #1B6C8A", css_text())
    assert any(r.kind == "palette" for r in cc.failures(cc.check_css(changed)))


def test_a_raw_colour_outside_root_fails() -> None:
    bad = css_text() + "\n.oops { color: #777777; }\n"
    assert any(r.kind == "raw-colour" for r in cc.failures(cc.check_css(bad)))
    named = css_text() + "\n.oops { background: red; }\n"
    assert any(r.kind == "raw-colour" for r in cc.failures(cc.check_css(named)))


def test_pale_text_on_a_surface_fails() -> None:
    bad = css_text() + "\n.oops { color: var(--grid); }\n"
    assert cc.failures(cc.check_css(bad))


def test_a_weak_meaningful_border_fails_but_a_decorative_hairline_passes() -> None:
    weak = css_text() + "\n.oops { border: 2px solid var(--paper); }\n"
    assert any(r.kind == "rule-border" for r in cc.failures(cc.check_css(weak)))
    hairline = css_text() + "\n.oops { border-top: 1px solid var(--grid); }\n"
    assert not cc.failures(cc.check_css(hairline))


def test_stylesheet_names_no_colour_outside_root() -> None:
    rows = cc.check_css(css_text())
    assert not [r for r in rows if r.kind == "raw-colour"]


def test_focus_ring_and_reduced_motion_are_in_the_stylesheet() -> None:
    css = css_text()
    assert re.search(r":focus-visible\s*\{[^}]*outline:\s*3px solid var\(--focus\)", css)
    assert "prefers-reduced-motion: reduce" in css
    assert re.search(r"prefers-reduced-motion: reduce\)\s*\{[^}]*animation:\s*none", css, re.S)


# ------------------------------------------------------------------ static markup rules
def js_files() -> list[Path]:
    return sorted([PUBLIC / "app.js", *(PUBLIC / "js").glob("*.js")])


def test_no_markup_is_built_from_strings() -> None:
    banned = re.compile(
        r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|"
        r"\beval\(|new Function\(|DOMParser"
    )
    hits = [
        f"{p.name}: {m.group()}" for p in js_files() for m in banned.finditer(p.read_text("utf-8"))
    ]
    assert not hits, hits


def test_no_external_resources_and_no_framework() -> None:
    for path in [PUBLIC / "index.html", CSS, *js_files()]:
        text = path.read_text("utf-8")
        urls = re.findall(r"https?://[^\s\"')]+", text)
        allowed = {
            "https://github.com/hasnaat93/citebase-kb",
            "https://citebase-kb.vercel.app/og.png",  # link previews need a full address
            "http://www.w3.org/2000/svg",
        }  # the SVG namespace is a name, not a request
        assert [u for u in urls if u not in allowed] == [], (path.name, urls)
        assert "@import" not in text and "@font-face" not in text


def test_every_referenced_file_exists() -> None:
    html = (PUBLIC / "index.html").read_text("utf-8")
    for ref in re.findall(r'(?:href|src|content)="(/[\w./-]+)"', html):
        assert (PUBLIC / ref.lstrip("/")).is_file(), ref
    for path in js_files():
        for rel in re.findall(r'from "(\./[\w./-]+)"', path.read_text("utf-8")):
            assert (path.parent / rel).is_file(), (path.name, rel)


def test_no_emoji_or_symbol_characters() -> None:
    allowed = {"\u00b7", "\u00a0", "\u2026"}
    for path in [PUBLIC / "index.html", CSS, *js_files()]:
        odd = {c for c in path.read_text("utf-8") if ord(c) > 127 and c not in allowed}
        assert not odd, (path.name, sorted(odd))


def test_index_html_carries_the_required_text() -> None:
    html = (PUBLIC / "index.html").read_text("utf-8")
    plain = re.sub(r"<[^>]+>", "", html)
    assert (
        "Kestrel Cold Logistics is invented. All data is synthetic. "
        "The role switch is a demo, not a login." in plain
    )
    assert FOOTER_TEXT.replace("GitHub", "").strip() in plain.replace("GitHub", "").replace(
        "  ", " "
    )
    assert 'rel="icon" href="/favicon.svg"' in html
    for needle in ('property="og:title"', 'property="og:description"', 'name="description"'):
        assert needle in html
    assert 'class="skip-link"' in html and "<main" in html and "<header" in html
    assert "<footer" in html and 'aria-label="Screens"' in html
    assert 'name="viewport"' in html


def test_role_selector_offers_exactly_the_config_roles() -> None:
    html = (PUBLIC / "index.html").read_text("utf-8")
    select = re.search(r'<select id="role".*?</select>', html, re.S)
    assert select is not None
    assert re.findall(r'<option value="(\w+)"', select.group()) == list(ROLES)
    js = (PUBLIC / "js" / "state.js").read_text("utf-8")
    roles = re.search(r"export const ROLES = (\[.*?\]);", js, re.S)
    assert roles is not None and json.loads(roles.group(1)) == list(ROLES)


# ------------------------------------------------------------------ example questions
def _js_strings(block: str) -> list[str]:
    return [json.loads(m) for m in re.findall(r'"(?:[^"\\]|\\.)*"', block)]


def eval_questions() -> set[str]:
    rows = [json.loads(line) for line in QUESTIONS_PATH.read_text("utf-8").splitlines() if line]
    return {r["question"] for r in rows}


def test_scenario_and_example_chips_are_real_eval_questions() -> None:
    js = (PUBLIC / "js" / "state.js").read_text("utf-8")
    scenario = re.search(r"SCENARIO_QUERY =\s*(\"(?:[^\"\\]|\\.)*\");", js)
    examples = re.search(r"EXAMPLES = \[(.*?)\];", js, re.S)
    assert scenario is not None and examples is not None
    chips = _js_strings(examples.group(1))
    assert len(chips) == 3
    questions = eval_questions()
    assert json.loads(scenario.group(1)) in questions
    assert all(c in questions for c in chips), [c for c in chips if c not in questions]


def test_support_examples_do_not_name_restricted_material() -> None:
    js = (PUBLIC / "js" / "state.js").read_text("utf-8")
    assert "Alder" not in js and "KB-029" not in js


# ------------------------------------------------------------------ JS stemmer agrees with Python
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_js_stemmer_matches_the_python_stemmer(tmp_path: Path) -> None:
    words = (
        "excursions alarming notified making used using processes queries stopped exceed need glass "
        "bus analysis running seen tied cities carried temperature temperatures sensors reporting "
        "door-open doors opened opening policies status process address classes passed 3.5 p95 v2 "
        "10 minutes hours is as go be see tied dies lied bed fed red seed freed agreed"
    ).split()
    script = tmp_path / "stem_probe.mjs"
    module_url = (PUBLIC / "js" / "stem.js").as_uri()
    script.write_text(
        f'import {{ stem }} from "{module_url}";\n'
        f"const words = {json.dumps(words)};\n"
        "console.log(JSON.stringify(words.map((w) => stem(w))));\n",
        encoding="utf-8",
    )
    done = subprocess.run(
        ["node", str(script)], capture_output=True, text=True, timeout=60, check=True
    )
    assert json.loads(done.stdout) == [stem(w) for w in words]

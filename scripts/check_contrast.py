"""WCAG contrast check for the web UI (plan 5 Identity, AC20).

    python scripts/check_contrast.py            # prints every pair, exit 1 on any failure
    python scripts/check_contrast.py --css FILE # check another stylesheet

`public/app.css` is the only place colours are defined: custom properties in its `:root` block.
This script recomputes the WCAG 2.x ratio (relative luminance, sRGB) for

1. every pair listed in plan 5 Identity (PLAN_PAIRS), with the ratio the plan states printed next
   to the computed one, and the plan's hex values compared with the stylesheet's;
2. a few extra pairs the screens use that the plan does not list (EXTRA_PAIRS);
3. every rule in the stylesheet that sets `color` and a background through var(): the pair must
   reach 4.5;
4. every rule that sets `color` through var() and no background: the colour must reach 4.5 on
   both page surfaces (paper and white);
5. every border or outline colour taken from a custom property: 3.0 against both surfaces. The
   gridline colour is decorative (hairlines and the ruled paper of the rank strip) and is the
   only exemption; it may not be used for text or as the only boundary of a control.

A raw colour (hex, rgb(), hsl(), a colour name) outside `:root` is a failure, so no colour can
escape the audit. Light theme only.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSS = ROOT / "public" / "app.css"

TEXT_MIN = 4.5
UI_MIN = 3.0

# The palette as written in plan 5 Identity (and the extra tints this UI adds). The stylesheet
# must carry exactly these values.
PLAN_PALETTE: dict[str, str] = {
    "paper": "#F4F7F8",
    "white": "#FFFFFF",
    "ink": "#12202B",
    "muted": "#44566A",
    "accent": "#0B5C7A",
    "alarm": "#B3261E",
    "amber": "#7A4E00",
    "amber-bg": "#FFF3D6",
    "green": "#1B5E34",
    "green-bg": "#E3F3E8",
    "conflict": "#9C1F18",
    "conflict-bg": "#FDE8E6",
    "grid": "#D5E0E6",
    "focus": "#0B5C7A",
}
EXTRA_PALETTE: dict[str, str] = {"tint": "#DCEEF5"}  # matched terms in the passage reader

# Surfaces text may sit on directly.
SURFACES = ("paper", "white")
DECORATIVE = frozenset({"grid"})


@dataclass(frozen=True)
class Pair:
    fg: str
    bg: str
    minimum: float
    stated: float | None  # the ratio the plan prints, None for pairs the plan does not list
    what: str


PLAN_PAIRS: tuple[Pair, ...] = (
    Pair("ink", "paper", TEXT_MIN, 15.4, "body text on paper"),
    Pair("muted", "paper", TEXT_MIN, 7.0, "muted text on paper"),
    Pair("muted", "white", TEXT_MIN, 7.5, "muted text on white panels"),
    Pair("accent", "paper", TEXT_MIN, 6.9, "links and accent text on paper"),
    Pair("white", "accent", TEXT_MIN, 7.4, "white text on accent buttons"),
    Pair("alarm", "paper", TEXT_MIN, 6.1, "alarm text on paper"),
    Pair("alarm", "white", TEXT_MIN, 6.5, "alarm text on white"),
    Pair("amber", "amber-bg", TEXT_MIN, 6.5, "SUPERSEDED / OUTDATED / DIVERGED label"),
    Pair("green", "green-bg", TEXT_MIN, 6.8, "FOUND / matches recording label"),
    Pair("conflict", "conflict-bg", TEXT_MIN, 6.8, "CONFLICT / NOT FOUND label"),
    Pair("focus", "paper", UI_MIN, None, "focus ring on paper"),
    Pair("focus", "white", UI_MIN, None, "focus ring on white"),
)

EXTRA_PAIRS: tuple[Pair, ...] = (
    Pair("ink", "white", TEXT_MIN, None, "body text on white panels"),
    Pair("accent", "white", TEXT_MIN, None, "links on white"),
    Pair("ink", "tint", TEXT_MIN, None, "matched term in a passage"),
    Pair("ink", "green-bg", TEXT_MIN, None, "verified span in a passage"),
    Pair("ink", "conflict-bg", TEXT_MIN, None, "nearest shared run in a passage"),
    Pair("ink", "amber-bg", TEXT_MIN, None, "notice text on amber"),
    Pair("muted", "tint", TEXT_MIN, None, "muted text on tint"),
    Pair("alarm", "conflict-bg", TEXT_MIN, None, "alarm text on conflict tint"),
    Pair("muted", "amber-bg", TEXT_MIN, None, "muted text on amber"),
    Pair("muted", "paper", UI_MIN, None, "input and dashed borders on paper"),
    Pair("muted", "white", UI_MIN, None, "input and dashed borders on white"),
    Pair("alarm", "white", UI_MIN, None, "dashed floor line on the strip"),
    Pair("accent", "white", UI_MIN, None, "strip line and points on white"),
)

_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_VAR_DECL = re.compile(r"(--[\w-]+)\s*:\s*([^;]+);")
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{6})$")
_RAW_COLOUR = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|hwb|lab|lch|oklch)\s*\(", re.I
)
_VAR_REF = re.compile(r"var\(\s*--([\w-]+)")
_NAMED = re.compile(
    r"(?:^|[\s:,(])(?:black|white|red|green|blue|gray|grey|silver|maroon|purple|teal|navy|orange|"
    r"yellow|lime|aqua|fuchsia|olive|brown|pink|gold|crimson)\b",
    re.I,
)


def luminance(hex_colour: str) -> float:
    if not _HEX.match(hex_colour):
        raise ValueError(f"not a #RRGGBB colour: {hex_colour!r}")
    h = hex_colour.lstrip("#")
    channels = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(fg: str, bg: str) -> float:
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


@dataclass(frozen=True)
class Row:
    kind: str  # plan | extra | rule-text | rule-border | palette | raw-colour
    what: str
    ratio: float | None
    minimum: float | None
    ok: bool
    note: str = ""


def strip_comments(css: str) -> str:
    return _COMMENT.sub("", css)


def root_variables(css: str) -> dict[str, str]:
    """Custom properties declared in the `:root` rule(s), name without the leading dashes."""
    out: dict[str, str] = {}
    for selector, body in _RULE.findall(strip_comments(css)):
        if selector.strip() == ":root":
            for name, value in _VAR_DECL.findall(body):
                out[name[2:]] = value.strip()
    return out


def _declarations(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in body.split(";"):
        if ":" in part:
            prop, _, value = part.partition(":")
            out[prop.strip().lower()] = value.strip()
    return out


def check_css(css: str) -> list[Row]:
    rows: list[Row] = []
    plain = strip_comments(css)
    colours = root_variables(css)

    # 1. the palette in the stylesheet is the palette in the plan
    for name, wanted in {**PLAN_PALETTE, **EXTRA_PALETTE}.items():
        got = colours.get(name)
        ok = got is not None and got.upper() == wanted.upper()
        rows.append(
            Row("palette", f"--{name} is {wanted}", None, None, ok, "" if ok else f"found {got}")
        )

    def value_of(name: str) -> str | None:
        v = colours.get(name)
        return v if v is not None and _HEX.match(v) else None

    # 2. listed pairs
    for kind, pairs in (("plan", PLAN_PAIRS), ("extra", EXTRA_PAIRS)):
        for p in pairs:
            fg, bg = value_of(p.fg), value_of(p.bg)
            if fg is None or bg is None:
                rows.append(
                    Row(kind, f"{p.fg} on {p.bg}: {p.what}", None, p.minimum, False, "missing")
                )
                continue
            r = ratio(fg, bg)
            note = ""
            if p.stated is not None and abs(round(r, 1) - p.stated) > 0.05:
                note = f"plan states {p.stated}, computed {r:.2f}"
            rows.append(
                Row(kind, f"{p.fg} on {p.bg}: {p.what}", r, p.minimum, r >= p.minimum, note)
            )

    # 3. raw colours outside :root
    for selector, body in _RULE.findall(plain):
        if selector.strip() == ":root":
            continue
        for prop, value in _declarations(body).items():
            if _RAW_COLOUR.search(value) or (
                prop in ("color", "background", "background-color", "border-color", "outline-color")
                and _NAMED.search(" " + value)
            ):
                rows.append(
                    Row(
                        "raw-colour",
                        f"{selector.strip()[:50]} {{ {prop}: {value} }}",
                        None,
                        None,
                        False,
                        "use a custom property from :root",
                    )
                )

    # 4. rules that set a text colour and (maybe) a background
    for selector, body in _RULE.findall(plain):
        sel = " ".join(selector.split())[:60]
        decl = _declarations(body)
        fg_ref = _VAR_REF.search(decl.get("color", ""))
        bg_value = decl.get("background-color") or decl.get("background") or ""
        bg_ref = _VAR_REF.search(bg_value)
        if fg_ref is None:
            continue
        fg_name = fg_ref.group(1)
        fg = value_of(fg_name)
        if fg is None:
            continue
        if fg_name in DECORATIVE:
            rows.append(
                Row("rule-text", f"{sel}: text in decorative --{fg_name}", None, TEXT_MIN, False)
            )
            continue
        if bg_ref is not None:
            bgs = [bg_ref.group(1)]
        else:
            bgs = list(SURFACES)
        for bg_name in bgs:
            bg = value_of(bg_name)
            if bg is None:
                continue
            r = ratio(fg, bg)
            rows.append(
                Row("rule-text", f"{sel}: --{fg_name} on --{bg_name}", r, TEXT_MIN, r >= TEXT_MIN)
            )

    # 5. meaningful borders and outlines
    for selector, body in _RULE.findall(plain):
        sel = " ".join(selector.split())[:60]
        for prop, value in _declarations(body).items():
            if not (prop.startswith("border") or prop.startswith("outline")):
                continue
            ref = _VAR_REF.search(value)
            if ref is None or ref.group(1) in DECORATIVE:
                continue
            fg = value_of(ref.group(1))
            if fg is None:
                continue
            for bg_name in SURFACES:
                bg = value_of(bg_name)
                if bg is None:
                    continue
                r = ratio(fg, bg)
                rows.append(
                    Row(
                        "rule-border",
                        f"{sel}: {prop} --{ref.group(1)} on --{bg_name}",
                        r,
                        UI_MIN,
                        r >= UI_MIN,
                    )
                )
    return rows


def failures(rows: list[Row]) -> list[Row]:
    return [r for r in rows if not r.ok]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--css", type=Path, default=DEFAULT_CSS)
    ap.add_argument("-q", "--quiet", action="store_true", help="print failures only")
    args = ap.parse_args(argv)
    rows = check_css(args.css.read_text(encoding="utf-8"))
    for r in rows:
        if args.quiet and r.ok:
            continue
        shown = "" if r.ratio is None else f"{r.ratio:5.2f}"
        need = "" if r.minimum is None else f">= {r.minimum}"
        print(f"{'ok  ' if r.ok else 'FAIL'} {r.kind:<11} {shown:>5} {need:<8} {r.what} {r.note}")
    bad = failures(rows)
    print(f"{len(rows)} checks, {len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

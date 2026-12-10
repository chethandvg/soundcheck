"""Checks the colour pairs of the probe page (both themes) against WCAG 2 contrast minimums.

Reads the custom properties straight from src/probe.html, so the numbers always match the page.
Text needs 4.5 : 1; the focus ring and the filled button's edge need 3 : 1.
Usage: python tools/contrast.py   (exit code 1 if a pair is too weak)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "src/probe.html"
TEXT = [
    ("ink", "bg"),
    ("ink", "card"),
    ("muted", "bg"),
    ("muted", "card"),
    ("good", "card"),
    ("bad", "card"),
    ("on-accent", "accent"),
]
UI = [("focus", "bg"), ("focus", "card"), ("accent", "card")]


def luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def main() -> int:
    css = PAGE.read_text(encoding="utf-8")
    blocks = re.findall(r":root\s*\{([^}]*)\}", css)
    themes = {"dark": blocks[0], "light": blocks[1]}
    bad = 0
    for theme, block in themes.items():
        tokens = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))
        for pairs, need in ((TEXT, 4.5), (UI, 3.0)):
            for fg, bg in pairs:
                r = ratio(tokens[fg], tokens[bg])
                ok = r >= need
                bad += not ok
                print(
                    f"{'PASS' if ok else 'FAIL'} {theme}: {fg} on {bg} {r:.2f} : 1 (needs {need})"
                )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

"""Build the StitchHaven Symbols font (ADR 0012).

Takes the 100 chart symbols out of DejaVu Sans Bold, renames the font "StitchHaven
Symbols" (the DejaVu/Bitstream Vera licence asks for a new name on modified fonts) and
writes backend/app/data/fonts/StitchHavenSymbols.ttf, plus an identical "StitchHaven
Key" copy for the small key on chart pages.

Usage (needs fontTools, a dev dependency):
    backend/.venv/bin/python tools/build_symbol_font.py path/to/DejaVuSans-Bold.ttf

DejaVu Sans Bold ships with matplotlib (mpl-data/fonts/ttf) and most Linux distributions.
The symbol list is app.symbols.SYMBOLS, so the font and the code never disagree.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.symbols import SYMBOLS  # noqa: E402

FONTS = ROOT / "backend" / "app" / "data" / "fonts"
# The second copy has its own name, for the small key printed on chart pages: PDF
# readers (StitchHaven's own included) treat the chart font's glyphs as chart squares.
VARIANTS = (
    ("StitchHaven Symbols", "StitchHavenSymbols", FONTS / "StitchHavenSymbols.ttf"),
    ("StitchHaven Key", "StitchHavenKey", FONTS / "StitchHavenKey.ttf"),
)


def build(source: Path) -> None:
    for family, postscript, out in VARIANTS:
        _build(source, family, postscript, out)


def _build(source: Path, family: str, postscript: str, out: Path) -> None:
    font = TTFont(source)
    options = subset.Options()
    options.name_IDs = []
    options.drop_tables += ["GSUB", "GPOS", "kern"]
    options.notdef_outline = True
    options.glyph_names = False
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[ord(" "), *(ord(s.char) for s in SYMBOLS)])
    subsetter.subset(font)

    name = font["name"]
    name.names = []
    note = (
        "Derived from DejaVu Sans Bold (Bitstream Vera licence, DejaVu changes public "
        "domain). Glyphs unchanged; renamed and reduced to the StitchHaven chart symbols."
    )
    for name_id, value in (
        (0, "Copyright (c) 2003 Bitstream, Inc. DejaVu changes are in the public domain."),
        (1, family),
        (2, "Regular"),
        (3, f"{family} 1.0"),
        (4, family),
        (5, "Version 1.0"),
        (6, f"{postscript}-Regular"),
        (10, note),
        (13, "Bitstream Vera Fonts licence; see StitchHavenSymbols-LICENSE.txt."),
    ):
        name.setName(value, name_id, 3, 1, 0x409)
        name.setName(value, name_id, 1, 0, 0)
    font["OS/2"].fsType = 0  # installable embedding: PDFs may embed it
    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(out)
    print(f"wrote {out} ({out.stat().st_size} bytes, {len(SYMBOLS)} symbols)")


if __name__ == "__main__":
    build(Path(sys.argv[1]))

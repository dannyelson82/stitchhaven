"""StitchHaven chart symbols and who gets which (addendum §5, ADR 0012).

``SYMBOLS`` is the set in the StitchHaven Symbols font (``app/data/fonts``), each with a
shape family and a tier: 1 bold plain shapes and outlines, 2 partial/patterned shapes and
signs, 3 letters and digits that can't be confused (no O/0, l/1/I, 6/9, b/d/p/q, ×),
4 the extra 155 that take a chart up to 255 threads: Greek and Cyrillic letters, money
and maths signs, pictures (chess, zodiac, tools...). Tier 4 was picked by drawing every
candidate at 18-count size and dropping any that looked like another symbol, turned or
mirrored (see docs/adr/0013-255-symbols.md), then checked by eye.

``assign`` gives every colour of a chart a symbol:
- colours closer than ΔE 15 never share a shape family;
- the most-used colours get the light, simple symbols (outlines, patterns, letters) and
  the small detail colours get bold filled shapes, so they stand out;
- remembered symbols (a person's "my symbols") come first when they don't clash.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.colour import delta_e_2000

FONT_PATH = Path(__file__).resolve().parent / "data" / "fonts" / "StitchHavenSymbols.ttf"
# Same glyphs under another name, for small keys beside a chart (see tools/build_symbol_font.py).
KEY_FONT_PATH = FONT_PATH.with_name("StitchHavenKey.ttf")
LOOK_ALIKE_DELTA_E = 15.0


@dataclass(frozen=True)
class Symbol:
    char: str
    family: str
    tier: int
    bold: bool


def _add(out: list[Symbol], chars: str, family: str, tier: int, bold: bool = False) -> None:
    out.extend(Symbol(c, family, tier, bold) for c in chars)


def _symbols() -> tuple[Symbol, ...]:
    s: list[Symbol] = []
    # Tier 1: bold plain shapes, then outlines.
    for char, family in (
        ("■", "square"), ("●", "circle"), ("▲", "triangle"), ("◆", "diamond"),
        ("★", "star"), ("♥", "heart"), ("♣", "club"), ("♠", "spade"), ("✚", "plus"),
        ("▬", "hbar"), ("▮", "vbar"), ("✿", "flower"), ("☀", "sun"), ("♪", "note"),
        ("⌂", "house"), ("⚑", "flag"), ("☁", "cloud"), ("☂", "umbrella"), ("✦", "spark"),
        ("◢", "corner"),
    ):  # fmt: skip
        _add(s, char, family, 1, bold=True)
    for char, family in (
        ("□", "square"), ("○", "circle"), ("△", "triangle"), ("◇", "diamond"),
        ("☆", "star"), ("♡", "heart"), ("♧", "club"), ("♤", "spade"), ("▭", "hbar"),
        ("▯", "vbar"), ("✧", "spark"),
    ):  # fmt: skip
        _add(s, char, family, 1)
    # Tier 2: partial and patterned shapes, signs.
    _add(s, "▣◧◩▤▥▦▧", "square", 2)
    _add(s, "◉◎◐", "circle", 2)
    _add(s, "◈", "diamond", 2)
    _add(s, "◭", "triangle", 2)
    _add(s, "⊕⊗⊙⊘", "circlesign", 2)
    _add(s, "⊞⊠⊡", "boxsign", 2)
    for char, family in (
        ("≡", "lines"), ("∞", "loop"), ("#", "hash"), ("%", "sign"), ("&", "sign2"),
        ("@", "at"), ("=", "lines2"), ("♫", "note"), ("☺", "face"),
    ):  # fmt: skip
        _add(s, char, family, 2)
    # Tier 3: letters and digits that can't be confused.
    _add(s, "ABCDEFGHJKLMNPRSTUVWYZ", "letter", 3)
    _add(s, "234578", "digit", 3)
    _add(s, "aehkmnrst", "lower", 3)
    _add(s, "ΩΣΦΨ", "greek", 3)
    # Tier 4: only used once a chart has more colours than tiers 1-3 cover.
    _add(s, "ДЖЛЦЧШЪЫЮѪ", "cyrillic", 4)
    _add(s, "Θ", "greekcap", 4)
    _add(s, "αβδζλπσε", "greeklower", 4)
    _add(s, "жфюыч", "cyrlower", 4)
    _add(s, "fgy", "latinlower", 4)
    _add(s, "$€£¥¢₴₹₽₺₪", "currency", 4)
    _add(s, "§¶®¤±÷?", "mark", 4)
    _add(s, "√∫∂∈⊂≠≤∴∠∝⊢⋈⊻∓≜", "math", 4)
    _add(s, "☈", "weather", 4)
    _add(s, "☎", "phone", 4, bold=True)
    _add(s, "☏", "phone", 4)
    _add(s, "☑☒", "checkbox", 4)
    _add(s, "☘❦❀", "plant", 4)
    _add(s, "☚✌", "hand", 4)
    _add(s, "☠☢☣⚠⚡", "hazard", 4)
    _add(s, "☥✝✠", "cross", 4)
    _add(s, "☪☭☮☯✡", "faith", 4)
    _add(s, "☻", "face2", 4, bold=True)
    _add(s, "☽", "moon", 4)
    _add(s, "♀♂♅⚭", "planet", 4)
    _add(s, "♈♉♋♌♍♎♏♐♑♓", "zodiac", 4)
    _add(s, "♔♚♖♜♘♞", "chess", 4)
    _add(s, "♬♭♮", "music", 4)
    _add(s, "♻♿♨", "recycle", 4)
    _add(s, "⚐⚱⛀⛃", "flag2", 4)
    _add(s, "⚒⚓⚔⚖⚗⚛⚜", "tool", 4)
    _add(s, "✂✆✇✈✉✎", "office", 4)
    _add(s, "⌘", "office", 4, bold=True)
    _add(s, "✔", "check", 4)
    _add(s, "✴✺✻", "asterisk", 4)
    _add(s, "✪✣", "star2", 4)
    _add(s, "❖❡❣❥", "ornament", 4)
    _add(s, "▰▱◔◫", "geo", 4)
    _add(s, "➜", "arrow", 4)
    _add(s, "ℵ℞№", "letterlike", 4)
    _add(s, "▚▒", "block", 4, bold=True)
    _add(s, "ÆŒ", "ligature", 4)
    _add(s, "⌬⏏", "technical", 4)
    _add(s, "⌨", "technical", 4, bold=True)
    _add(s, "◘◙", "inverse", 4, bold=True)
    return tuple(s)


SYMBOLS: tuple[Symbol, ...] = _symbols()
BY_CHAR: dict[str, Symbol] = {s.char: s for s in SYMBOLS}
# Light, simple symbols for the colours used most: outlines first, then patterns/signs,
# then letters. Bold filled shapes are kept for small detail colours.
LIGHT_ORDER: tuple[Symbol, ...] = tuple(
    sorted((s for s in SYMBOLS if not s.bold), key=lambda s: s.tier)
)
BOLD_ORDER: tuple[Symbol, ...] = tuple(s for s in SYMBOLS if s.bold)

MAX_SYMBOLS = 255  # palette indices 1-255 (0 is empty fabric)
assert len(SYMBOLS) == MAX_SYMBOLS and len(BY_CHAR) == MAX_SYMBOLS


@dataclass(frozen=True)
class SymbolColour:
    """One chart colour: its Lab value, how many stitches use it, and a remembered key."""

    lab: tuple[float, float, float]
    count: int
    key: str | None = None  # e.g. "DMC 310", to look up remembered symbols


def assign(
    colours: Sequence[SymbolColour], remembered: Mapping[str, str] | None = None
) -> list[str]:
    """A symbol for each colour, in the same order. Raises if there are over 255."""
    n = len(colours)
    if n > len(SYMBOLS):
        raise ValueError(f"{n} colours, but only {len(SYMBOLS)} symbols")
    near: list[list[int]] = [[] for _ in range(n)]
    for a in range(n):
        for b in range(a + 1, n):
            if delta_e_2000(colours[a].lab, colours[b].lab) < LOOK_ALIKE_DELTA_E:
                near[a].append(b)
                near[b].append(a)

    chosen: dict[int, Symbol] = {}
    used: set[str] = set()

    def fits(index: int, symbol: Symbol) -> bool:
        if symbol.char in used:
            return False
        return all(chosen[b].family != symbol.family for b in near[index] if b in chosen)

    # 1. Remembered symbols, when they still fit.
    for index, colour in enumerate(colours):
        char = (remembered or {}).get(colour.key or "")
        symbol = BY_CHAR.get(char or "")
        if symbol is not None and fits(index, symbol):
            chosen[index] = symbol
            used.add(symbol.char)

    # 2. The rest: the most-used half picks from the light list, the others from the bold
    # list. Within each, colours with the most look-alikes choose first.
    ranked = sorted(range(n), key=lambda i: -colours[i].count)
    busy = set(ranked[: (n + 1) // 2])
    order = sorted(
        (i for i in range(n) if i not in chosen), key=lambda i: (-len(near[i]), ranked.index(i))
    )
    for index in order:
        first, second = (LIGHT_ORDER, BOLD_ORDER) if index in busy else (BOLD_ORDER, LIGHT_ORDER)
        pick = next((s for s in (*first, *second) if fits(index, s)), None)
        if pick is None:  # every free symbol clashes: take the first free one
            pick = next(s for s in (*first, *second) if s.char not in used)
        chosen[index] = pick
        used.add(pick.char)
    return [chosen[i].char for i in range(n)]


def clashes(colours: Sequence[SymbolColour], symbols: Sequence[str]) -> list[tuple[int, int]]:
    """Pairs of look-alike colours (ΔE < 15) whose symbols share a shape family."""
    out: list[tuple[int, int]] = []
    for a in range(len(colours)):
        for b in range(a + 1, len(colours)):
            fa, fb = BY_CHAR.get(symbols[a]), BY_CHAR.get(symbols[b])
            if fa is None or fb is None or fa.family != fb.family:
                continue
            if delta_e_2000(colours[a].lab, colours[b].lab) < LOOK_ALIKE_DELTA_E:
                out.append((a, b))
    return out

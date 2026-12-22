"""StitchHaven: every DMC thread code the chart readers should know (ADR 0037).

One place that turns what a chart prints ("310", "DMC 310", "White", "Blanc", "Snow
White", "5200", "1", "E321") into a DMC thread, so every reader recognises the same
codes.

- **Stranded cotton** (the everyday range, 525 colours): the shipped catalogue
  (`app/data/threads/dmc.csv`), with its screen colour. ``exact`` is ``True``.
- **Light Effects (E), Étoile (C), Satin (S), Diamant (D):** DMC numbers them after
  the stranded colour they're closest to (E321 is a red like 321). There is no free
  colour list for them, so their colour is that stranded colour (or the community
  value the inherited table carries for six Light Effects threads) and ``exact`` is
  ``False``: readers say the colour is approximate.
- **Diamant Grandé (G)** and **Rayon** (30000 + the stranded number, discontinued)
  likewise borrow the stranded colour.
- **Variegated (48–126), Color Variations (4000s), Coloris (4500s), Metallic Pearl
  Cotton (5282, 5283), Tapestry wool (7000s)**, and specialty codes with no stranded
  twin (E130): recognised as DMC codes, but there's no colour to borrow; ``hex`` is
  ``None`` and the reader shows grey with a warning.

The owner chose approximate colours over copying a specialty colour list: none is
openly licensed (ADR 0037).

Pure functions; no database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.threads import shipped

_SPECIALTY_LINES = {
    "E": "Light Effects",
    "C": "Étoile",
    "S": "Satin",
    "D": "Diamant",
    "G": "Diamant Grandé",
}
_SPECIALTY = re.compile(r"^([ECSDG])\s*-?\s*(\d{1,4})$", re.IGNORECASE)
_NUMBER = re.compile(r"^0*(\d{1,5})$")
_RAYON = 30000
"""Rayon (discontinued, still on older charts) is 30000 + the stranded number: 30310."""
_PREFIX = re.compile(r"^(?:dmc)\b\s*[-:#]?\s*", re.IGNORECASE)

_WORDS = {
    "white": "blanc",
    "blanc": "blanc",
    "blanco": "blanc",
    "bianco": "blanc",
    "weiss": "blanc",
    "weiß": "blanc",
    "ecru": "ecru",
    "écru": "ecru",
    "b5200": "B5200",
    "b 5200": "B5200",
    "b-5200": "B5200",
    "5200": "B5200",
    "snow white": "B5200",
    "blanc neige": "B5200",
}

# Community colours the inherited table (`app/dmc_catalog.py`) carries for six Light
# Effects threads; other specialty threads take their stranded base colour.
_LIGHT_EFFECTS = {
    "E321": ("Light Effects-Red", "#c41e3a"),
    "E301": ("Light Effects-Gold", "#d4af37"),
    "E168": ("Light Effects-Silver", "#c8c8cd"),
    "E3852": ("Light Effects-Gold Dark", "#b48c28"),
    "E703": ("Light Effects-Green", "#6eaa46"),
    "E747": ("Light Effects-Blue", "#96bed2"),
}


@dataclass(frozen=True)
class DmcThread:
    code: str
    """As in the catalogue: "310", "01", "blanc", "ecru", "B5200", "E321", "115"."""
    name: str
    hex: str | None
    """Screen colour ("#rrggbb"), or ``None`` for threads that change colour."""
    exact: bool
    """``True`` for a stranded colour (or a listed Light Effects colour); ``False`` when
    the colour is borrowed from the stranded base, or unknown."""
    line: str
    """"Stranded cotton", "Light Effects", "Étoile", "Satin", "Diamant", "Variegated",
    "Color Variations" or "Coloris"."""


@lru_cache(maxsize=1)
def _stranded() -> dict[str, DmcThread]:
    return {
        thread.code.lower(): DmcThread(
            thread.code, thread.name, thread.hex, True, "Stranded cotton"
        )
        for thread in shipped("DMC")
    }


def _number_line(number: int) -> str | None:
    if number in (5282, 5283):
        return "Metallic Pearl Cotton"
    if 7000 <= number <= 7999:
        return "Tapestry wool"
    if 48 <= number <= 126:
        return "Variegated"
    if 4000 <= number <= 4260:
        return "Color Variations"
    if 4500 <= number <= 4530:
        return "Coloris"
    return None


def _stranded_key(value: int) -> str:
    return f"{value:02d}" if 1 <= value <= 35 else str(value)


def _clean(text: str) -> str:
    cleaned = _PREFIX.sub("", text.strip())
    return " ".join(cleaned.split()).strip(".,;:()")


def find(text: str) -> DmcThread | None:
    """The DMC thread a chart means by ``text``, or ``None`` if it isn't a DMC code."""
    cleaned = _clean(text)
    if not cleaned:
        return None
    stranded = _stranded()
    lowered = cleaned.lower()
    if lowered in _WORDS:
        return stranded.get(_WORDS[lowered].lower())
    if lowered in stranded:
        return stranded[lowered]
    number = _NUMBER.match(cleaned)
    if number is not None:
        value = int(number.group(1))
        key = _stranded_key(value)
        if key in stranded:
            return stranded[key]
        if value > _RAYON:
            base = stranded.get(_stranded_key(value - _RAYON))
            if base is None:
                return None
            name = f"Rayon {value} (like {base.code} {base.name})"
            return DmcThread(str(value), name, base.hex, False, "Rayon")
        line = _number_line(value)
        return DmcThread(str(value), f"{line} {value}", None, False, line) if line else None
    special = _SPECIALTY.match(cleaned)
    if special is None:
        return None
    letter, digits = special.group(1).upper(), str(int(special.group(2)))
    code = f"{letter}{digits}"
    line = _SPECIALTY_LINES[letter]
    if code in _LIGHT_EFFECTS:
        name, colour = _LIGHT_EFFECTS[code]
        return DmcThread(code, name, colour, True, line)
    base = stranded.get("b5200" if digits == "5200" else _stranded_key(int(digits)))
    if base is None:  # E130, E135 and others with no cotton twin: no colour to borrow
        return DmcThread(code, f"{line} {code}", None, False, line)
    return DmcThread(code, f"{line} {code} (like {base.code} {base.name})", base.hex, False, line)


def codes_in_text() -> frozenset[str]:
    """Upper-case codes a text reader may take as a thread number on their own: the
    stranded codes as printed, never words like "WHITE" (part of names such as
    "Antique White") or specialty codes (a symbol read as a letter would turn 310
    into C310)."""
    return frozenset(code.upper() for code in _stranded())

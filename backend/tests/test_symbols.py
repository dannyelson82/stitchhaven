"""StitchHaven: symbol set, font and assignment rules (addendum §5, ADR 0012)."""

from __future__ import annotations

from fontTools.ttLib import TTFont  # type: ignore[import-untyped]

from app.colour import hex_to_lab
from app.symbols import BY_CHAR, FONT_PATH, SYMBOLS, SymbolColour, assign, clashes

NEVER = set("×xX◄►bdpq69O0lI1")


def _colour(hex_code: str, count: int, key: str | None = None) -> SymbolColour:
    return SymbolColour(lab=hex_to_lab(hex_code), count=count, key=key)


def test_the_set_has_255_distinct_safe_symbols() -> None:
    chars = [s.char for s in SYMBOLS]
    assert len(chars) == 255 == len(set(chars))
    assert not NEVER & set(chars)
    assert {s.tier for s in SYMBOLS} == {1, 2, 3, 4}
    # The first 100 are unchanged, so existing charts keep their symbols.
    assert all(s.tier < 4 for s in SYMBOLS[:100])


def test_the_font_draws_every_symbol() -> None:
    font = TTFont(FONT_PATH)
    cmap = font.getBestCmap()
    assert all(ord(s.char) in cmap for s in SYMBOLS)
    assert font["name"].getDebugName(1) == "StitchHaven Symbols"
    assert font["OS/2"].fsType == 0  # PDFs may embed it


def test_look_alike_colours_never_share_a_shape_family() -> None:
    # Five reds close together, three blues close together, black and white.
    colours = [
        _colour(h, c)
        for h, c in (
            ("#C8102E", 900), ("#C41E3A", 800), ("#BA0C2F", 50), ("#D2122E", 40),
            ("#B22234", 30), ("#1F4E9C", 700), ("#22509F", 20), ("#1C4A96", 10),
            ("#000000", 600), ("#FFFFFF", 500),
        )
    ]  # fmt: skip
    symbols = assign(colours)
    assert len(set(symbols)) == len(colours)
    assert clashes(colours, symbols) == []


def test_busy_colours_get_light_symbols_and_detail_colours_bold_ones() -> None:
    colours = [_colour("#000000", 5000), _colour("#FFFF00", 4000), _colour("#00A000", 3)]
    symbols = assign(colours)
    assert not BY_CHAR[symbols[0]].bold
    assert not BY_CHAR[symbols[1]].bold
    assert BY_CHAR[symbols[2]].bold


def test_remembered_symbols_win_unless_they_clash() -> None:
    colours = [_colour("#C8102E", 10, "DMC 321"), _colour("#C41E3A", 10, "DMC 666")]
    # Both remembered as squares: the second would clash with the first, so it changes.
    symbols = assign(colours, {"DMC 321": "■", "DMC 666": "□"})
    assert symbols[0] == "■"
    assert symbols[1] != "□" and BY_CHAR[symbols[1]].family != "square"


def _many(n: int) -> list[SymbolColour]:
    return [
        _colour(f"#{(i * 37) % 256:02X}{(i * 91) % 256:02X}{(i * 53) % 256:02X}", n - i)
        for i in range(n)
    ]


def test_a_100_colour_chart_gets_100_symbols() -> None:
    symbols = assign(_many(100))
    assert len(set(symbols)) == 100


def test_a_255_colour_chart_gets_255_symbols_and_256_is_too_many() -> None:
    symbols = assign(_many(255))
    assert len(set(symbols)) == 255
    import pytest

    with pytest.raises(ValueError):
        assign(_many(256))


def test_small_charts_only_use_the_first_100() -> None:
    symbols = assign(_many(40))
    assert all(BY_CHAR[s].tier < 4 for s in symbols)

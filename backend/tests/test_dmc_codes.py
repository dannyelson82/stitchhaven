"""StitchHaven (ADR 0037): every DMC code, in every spelling, in every reader."""

from __future__ import annotations

import pytest

from app.colour_squares_pdf import _specialty
from app.dmc_catalog import _DMC_CATALOG, dmc_name, nearest_dmc
from app.dmc_codes import codes_in_text, find
from app.dmc_colors import FALLBACK_HEX, display_hex, dmc_hex
from app.engine_d.legend import _dmc, _hex_of, _known
from app.flosscross_pdf import _thread_hex, _thread_name
from app.formats.oxs import parse_oxs
from app.formats.pat import _dmc_code
from app.progress_import.pk_threads import _code_in
from app.threads import shipped

STRANDED = shipped("DMC")


def _hex(code: str) -> str:
    """The colour `find` gives a code that has one."""
    thread = find(code)
    assert thread is not None and thread.hex is not None
    return thread.hex


def _name(code: str) -> str:
    thread = find(code)
    assert thread is not None
    return thread.name


def test_every_stranded_colour_is_found_exactly() -> None:
    assert len(STRANDED) == 525
    for thread in STRANDED:
        found = find(thread.code)
        assert found is not None and found.exact
        assert (found.code, found.hex) == (thread.code, thread.hex)


@pytest.mark.parametrize(
    ("printed", "code"),
    [
        ("310", "310"),
        ("DMC 310", "310"),
        ("dmc-310", "310"),
        ("DMC #310", "310"),
        ("0310", "310"),
        ("1", "01"),
        ("01", "01"),
        ("White", "blanc"),
        ("BLANC", "blanc"),
        ("Snow White", "B5200"),
        ("5200", "B5200"),
        ("b5200", "B5200"),
        ("Ecru", "ecru"),
        ("Écru", "ecru"),
        ("e321", "E321"),
        ("E 3821", "E3821"),
        ("C5200", "C5200"),
        ("115", "115"),
        ("4030", "4030"),
        ("4510", "4510"),
    ],
)
def test_spellings(printed: str, code: str) -> None:
    found = find(printed)
    assert found is not None and found.code == code


@pytest.mark.parametrize(
    "text", ["", "Black", "Antique White", "36", "999", "X310", "29999", "40000", "14 ct"]
)
def test_not_dmc_codes(text: str) -> None:
    assert find(text) is None


def test_specialty_threads() -> None:
    listed = find("E321")
    assert listed is not None and listed.exact and listed.line == "Light Effects"
    borrowed = find("E3821")
    assert borrowed is not None and not borrowed.exact
    assert borrowed.hex == _hex("3821")
    assert "like 3821" in borrowed.name
    assert _hex("C5200") == _hex("B5200")
    rayon = find("30310")
    assert rayon is not None and rayon.line == "Rayon" and rayon.hex == _hex("310")
    grande = find("G3821")
    assert grande is not None and grande.line == "Diamant Grandé" and grande.hex is not None
    no_twin = find("E130")  # a Light Effects colour with no cotton of the same number
    assert no_twin is not None and no_twin.hex is None
    for code, line in (
        ("115", "Variegated"),
        ("4030", "Color Variations"),
        ("4510", "Coloris"),
        ("5282", "Metallic Pearl Cotton"),
        ("7310", "Tapestry wool"),
    ):
        thread = find(code)
        assert thread is not None and thread.line == line and thread.hex is None


def test_text_codes_are_stranded_only() -> None:
    codes = codes_in_text()
    assert len(codes) == 525 and "310" in codes and "B5200" in codes
    assert "WHITE" not in codes and "E321" not in codes


def test_inherited_table_now_has_every_stranded_colour() -> None:
    """Types B/C and E match colours against it; Pattern Maker and PCStitch name threads
    from it. It had 228 colours; "438" isn't a DMC colour."""
    for thread in STRANDED:
        assert thread.code.lower() in _DMC_CATALOG
    assert "438" not in _DMC_CATALOG
    assert dmc_name("01") == _name("01")
    assert dmc_name("E3821") is not None and dmc_name("Antique White") is None
    # A new 01–35 colour can now be matched from its colour alone.
    rgb = tuple(int(_hex("17")[i : i + 2], 16) / 255 for i in (1, 3, 5))
    assert nearest_dmc((rgb[0], rgb[1], rgb[2])).code == "17"


def test_type_a_colours() -> None:
    """Type A had 33 colours: any other showed grey and was flagged."""
    for thread in STRANDED:
        assert dmc_hex(thread.code) is not None
    assert dmc_hex("White") == _hex("blanc")
    assert dmc_hex("E3821") is None  # approximate: flagged …
    assert display_hex("E3821") == _hex("3821")  # … not grey
    assert display_hex("115") == FALLBACK_HEX


def test_flosscross_colours() -> None:
    assert _thread_hex("DMC", "White") == _hex("blanc")
    assert _thread_hex("DMC", "1") == _hex("01")
    assert _thread_hex("DMC", "E3821") is None
    assert _thread_name("DMC", "E3821").startswith("Light Effects")


def test_photo_reader_codes() -> None:
    known = _dmc()
    assert _known(known, "310") == ("310", "Black")
    assert _known(known, "E321") == ("E321", "Light Effects-Red")
    assert _known(known, "WHITE") is None  # part of "Antique White"
    assert _known(known, "E130") is None  # no colour: never guessed from a photo
    assert _hex_of("E3821") == _hex("3821")


def test_pattern_keeper_codes() -> None:
    assert _code_in("(12) E321", None) == "E321"
    assert _code_in("(12) 310", None) == "310"
    # With a known list, a specialty code is taken only if it's on that list.
    assert _code_in("C310", frozenset({"310"})) == "310"
    assert _code_in("C310", frozenset({"310", "C310"})) == "C310"


def test_colour_squares_codes() -> None:
    assert _specialty("e321") is not None
    assert _specialty("white") is None


def test_pcstitch_codes() -> None:
    assert _dmc_code("DMC", "310") == "310"
    assert _dmc_code("DMC", "E321") == "E321"
    assert _dmc_code("DMC", "Black") is None
    assert _dmc_code("Anchor", "403") is None


def _oxs(number: str, colour: str | None) -> bytes:
    colour_attr = f' color="{colour}"' if colour else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<chart>
<properties oxsversion="1.0" chartwidth="2" chartheight="1" charttitle="t" palettecount="1"/>
<palette>
<palette_item index="0" number="cloth" name="cloth" color="FFFFFF"/>
<palette_item index="1" number="{number}" name="Thread"{colour_attr}/>
</palette>
<fullstitches><stitch x="0" y="0" palindex="1"/></fullstitches>
</chart>""".encode()


def test_oxs_colours() -> None:
    new_colour = parse_oxs(_oxs("DMC 3841", None))
    assert new_colour.palette[0].rgb_hex.lower() == _hex("3841")
    assert not new_colour.warnings
    specialty = parse_oxs(_oxs("DMC E3821", None))
    assert specialty.palette[0].rgb_hex.lower() == _hex("3821")
    assert any("approximate" in w for w in specialty.warnings)

"""StitchHaven (ADR 0035): the chart edits an agent asks for (pure functions)."""

from __future__ import annotations

import pytest

from app.mcp import edits
from app.mcp.edits import Chart, EditError, Thread, apply, cells_text, colour_of


def _chart(width: int = 6, height: int = 4) -> Chart:
    return Chart(
        width=width,
        height=height,
        palette=[
            Thread("DMC", "310", "Black", "#000000"),
            Thread("DMC", "666", "Bright Red", "#e31d42"),
        ],
        full=[0] * (width * height),
    )


def test_colours_by_key_number_thread_number_or_fabric() -> None:
    chart = _chart()
    assert colour_of(chart, 2) == 2
    assert colour_of(chart, "666") == 2
    assert colour_of(chart, "DMC 310") == 1
    assert colour_of(chart, "dmc 310") == 1
    assert colour_of(chart, "empty") == 0
    assert colour_of(chart, 0) == 0
    with pytest.raises(EditError, match="add_thread"):
        colour_of(chart, "321")
    with pytest.raises(EditError, match="isn't in the key"):
        colour_of(chart, 3)
    with pytest.raises(EditError):
        colour_of(chart, True)


def test_paint_rect_and_read_back() -> None:
    chart = _chart()
    apply(chart, [{"op": "rect", "colour": 1, "x": 1, "y": 1, "width": 3, "height": 2}])
    apply(chart, [{"op": "paint", "colour": "666", "cells": [[0, 0], [5, 3]]}])
    assert cells_text(chart, 0, 0, 6, 4) == [
        "2 . . . . .",
        ". 1 1 1 . .",
        ". 1 1 1 . .",
        ". . . . . 2",
    ]


def test_rows_write_what_read_cells_gives() -> None:
    chart = _chart()
    rows = [". 2 2", "1 . 1"]
    apply(chart, [{"op": "rows", "x": 2, "y": 1, "rows": rows}])
    assert cells_text(chart, 2, 1, 3, 2) == rows
    with pytest.raises(EditError, match="isn't a key number"):
        apply(chart, [{"op": "rows", "x": 0, "y": 0, "rows": ["1 x"]}])
    with pytest.raises(EditError, match="outside the chart"):
        apply(chart, [{"op": "rows", "x": 5, "y": 0, "rows": ["1 1"]}])


def test_fill_only_reaches_touching_squares_of_the_same_colour() -> None:
    chart = _chart(5, 3)
    apply(chart, [{"op": "rect", "colour": 1, "x": 2, "y": 0, "width": 1, "height": 3}])
    apply(chart, [{"op": "fill", "colour": 2, "x": 0, "y": 0}])
    assert cells_text(chart, 0, 0, 5, 3) == ["2 2 1 . .", "2 2 1 . .", "2 2 1 . ."]


def test_replace_in_a_box_or_everywhere() -> None:
    chart = _chart(4, 1)
    apply(chart, [{"op": "rect", "colour": 1, "x": 0, "y": 0}])
    apply(chart, [{"op": "replace", "from": 1, "to": 2, "x": 0, "y": 0, "width": 2}])
    assert cells_text(chart, 0, 0, 4, 1) == ["2 2 1 1"]
    apply(chart, [{"op": "replace", "from": "310", "to": 0}])
    assert cells_text(chart, 0, 0, 4, 1) == ["2 2 . ."]


def test_half_stitch_and_full_stitch_share_a_square() -> None:
    chart = _chart(3, 1)
    apply(chart, [{"op": "paint", "colour": 1, "cells": [[0, 0]]}])
    apply(chart, [{"op": "half", "colour": 2, "cells": [[0, 0]], "direction": "\\"}])
    assert chart.full[0] == 0 and chart.half == [2, 0, 0] and chart.half_dir == [2, 0, 0]
    apply(chart, [{"op": "paint", "colour": 1, "cells": [[0, 0]]}])
    assert chart.full[0] == 1 and chart.half == [0, 0, 0] and chart.half_dir == [0, 0, 0]


def test_backstitch_and_knots() -> None:
    chart = _chart()
    apply(
        chart,
        [
            {"op": "backstitch", "colour": 1, "lines": [[0, 0, 6, 4], [1, 1, 1.5, 2]]},
            {"op": "knots", "colour": 2, "cells": [[2, 3]]},
        ],
    )
    assert len(chart.backstitch) == 2
    assert chart.knots == [{"x": 2.5, "y": 3.5, "palette_index": 2}]
    apply(chart, [{"op": "remove_backstitch", "lines": [[6, 4, 0, 0]]}])  # either way round
    assert [b["x2"] for b in chart.backstitch] == [1.5]
    apply(chart, [{"op": "remove_knots", "cells": [[2, 3]]}])
    assert chart.knots == []
    with pytest.raises(EditError, match="off the chart"):
        apply(chart, [{"op": "backstitch", "colour": 1, "lines": [[0, 0, 7, 0]]}])
    with pytest.raises(EditError, match="needs a thread"):
        apply(chart, [{"op": "backstitch", "colour": 0, "lines": [[0, 0, 1, 0]]}])


def test_add_thread_by_number_or_nearest_colour() -> None:
    chart = _chart()
    done = apply(
        chart, [{"op": "add_thread", "code": "321"}, {"op": "add_thread", "hex": "#ffffff"}]
    )
    assert chart.palette[2].code == "321" and "colour 3" in done[0]
    assert chart.palette[3].code in ("B5200", "BLANC", "White", "blanc")  # the whitest DMC
    assert "already" in apply(chart, [{"op": "add_thread", "code": "310"}])[0]
    with pytest.raises(EditError, match="isn't a known thread"):
        apply(chart, [{"op": "add_thread", "code": "99999"}])


def test_remove_thread_renumbers_the_key() -> None:
    chart = _chart(3, 1)
    apply(chart, [{"op": "add_thread", "code": "321"}])
    apply(chart, [{"op": "rows", "x": 0, "y": 0, "rows": ["1 2 3"]}])
    apply(chart, [{"op": "backstitch", "colour": 3, "lines": [[0, 0, 1, 1]]}])
    apply(chart, [{"op": "backstitch", "colour": 2, "lines": [[1, 0, 2, 1]]}])
    apply(chart, [{"op": "remove_thread", "colour": "666"}])
    assert [t.code for t in chart.palette] == ["310", "321"]
    assert cells_text(chart, 0, 0, 3, 1) == ["1 . 2"]
    assert [b["palette_index"] for b in chart.backstitch] == [2]  # 666's line went
    apply(chart, [{"op": "remove_thread", "colour": 2, "replace_with": 1}])
    assert cells_text(chart, 0, 0, 3, 1) == ["1 . 1"]
    assert [b["palette_index"] for b in chart.backstitch] == [1]


def test_a_bad_operation_names_itself() -> None:
    chart = _chart()
    with pytest.raises(EditError, match=r"Operation 2 \(paint\)"):
        apply(chart, [{"op": "rect", "colour": 1}, {"op": "paint", "colour": 1, "cells": [[9, 9]]}])
    with pytest.raises(EditError, match="'op' must be one of"):
        apply(chart, [{"op": "explode"}])


def test_nearest_threads() -> None:
    found = edits.nearest_threads("000000", "DMC", 1)
    assert found[0][0].code == "310"
    with pytest.raises(EditError):
        edits.nearest_threads("#12", "DMC")

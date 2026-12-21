"""StitchHaven engine D: charts from photos and scans, without AI (phase 0.9, ADR 0015).

Specification §5.3, steps 1-5 and 8 (6, the legend, and 7, AI, come separately):

1. :mod:`.page`: upright picture, find the sheet of paper and straighten it.
2. :mod:`.grid`: find the grid lines (line-shaped dark pixels, projected on each axis),
   their spacing and the grid's extent; every line is placed where it really is, so a
   slightly curved photo doesn't drift.
3. :mod:`.cells`: one small crop per square.
4. :mod:`.classify`: colour-block charts are grouped by colour, symbol charts by the
   symbol's shape, symbols on colour by colour then symbol. Unsure squares are marked.

Everything is measured on the picture at hand; nothing is tuned per file. The result
pre-fills the usual import wizard, where the user checks and fixes it.
"""

from app.engine_d import gallery  # StitchHaven (ADR 0023)
from app.engine_d.detect import (
    EngineDResult,
    detect_engine_d,
    detect_engine_d_image,
    is_scanned_pdf,
)

__all__ = [
    "EngineDResult",
    "detect_engine_d",
    "detect_engine_d_image",
    "gallery",
    "is_scanned_pdf",
]

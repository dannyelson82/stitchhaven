"""Engine D pipeline: picture → grid of threads for the import wizard (ADR 0015)."""

from __future__ import annotations

import base64
import io
import itertools
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.image import ImageError, load_rgb
from app.engine_d.cells import Cells, crop_side, cut_cells, grid_corners
from app.engine_d.classify import Grouping, group_cells
from app.engine_d.grid import Grid, find_grid
from app.engine_d.legend import read_legend
from app.engine_d.light import flatten_light
from app.engine_d.page import find_page, straighten
from app.schemas import DetectionWarning
from app.symbols import SYMBOLS

LONG_SIDE = 4000
PDF_DPI = 300
MAX_SQUARES = 1000
SYMBOL_PREVIEW_PX = 48
SMALL_SQUARE_PX = 20
"""Below this, symbols in a photo are hard to tell apart: ask for a closer photo."""

# Placeholder colours for symbol charts (the picture has no thread colours): easy to
# tell apart in the preview; the user picks the real threads in the wizard.
PLACEHOLDERS = (
    "#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948", "#b07aa1",
    "#ff9da7", "#9c755f", "#bab0ac", "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728",
    "#9467bd", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
)  # fmt: skip


@dataclass
class EngineDPaletteEntry:
    code: str
    """Always empty: the picture doesn't say which thread (the legend step will)."""
    name: str
    rgb_hex: str
    symbol_key: str
    symbol_svg: str | None = None
    symbol_glyph: None = None
    """Same shape as the PDF engines' entries (no glyph position in a picture)."""


@dataclass
class EngineDResult:
    columns: int
    rows: int
    cells: list[int]
    palette: list[EngineDPaletteEntry]
    confidence: float
    warnings: list[DetectionWarning] = field(default_factory=list)
    uncertain_cells: list[int] = field(default_factory=list)
    seconds: float = 0.0
    picture: NDArray[np.uint8] | None = None
    """The straightened, evenly lit picture the squares were cut from."""
    corners: NDArray[np.float64] | None = None
    """Its grid corners (:func:`app.engine_d.cells.grid_corners`), for the gallery."""


def _lab_to_hex(lab: NDArray[np.float64]) -> str:
    pixel = np.array([[lab]], dtype=np.float32)
    rgb = cv2.cvtColor(pixel, cv2.COLOR_LAB2RGB)[0, 0]
    r, g, b = (int(round(float(np.clip(v, 0, 1)) * 255)) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _symbol_svg(rgb: NDArray[np.uint8], box: NDArray[np.float64]) -> str:
    """The square as it looks in the picture, as a self-contained SVG (same form as
    the PDF engines' symbol previews)."""
    x0, y0, x1, y1 = box
    pad = 0.15 * (x1 - x0)
    left, top = max(0, int(x0 + pad)), max(0, int(y0 + pad))
    right, bottom = min(rgb.shape[1], int(x1 - pad)), min(rgb.shape[0], int(y1 - pad))
    crop = Image.fromarray(rgb[top : max(bottom, top + 1), left : max(right, left + 1)])
    crop = crop.resize((SYMBOL_PREVIEW_PX, SYMBOL_PREVIEW_PX), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    size = SYMBOL_PREVIEW_PX
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
        f'<image width="{size}" height="{size}" href="data:image/png;base64,{data}"/></svg>'
    )


def detect_engine_d_image(
    rgb: NDArray[np.uint8], more_keys: Iterable[NDArray[np.uint8]] = ()
) -> EngineDResult | None:
    """``None`` when no chart grid is found (the wizard then starts empty).
    ``more_keys``: pictures that may hold the chart's key (read only if needed)."""
    started = time.monotonic()
    warnings: list[DetectionWarning] = []
    corners = find_page(rgb)
    if corners is not None:
        rgb = straighten(rgb, corners)
        warnings.append(DetectionWarning(code="detection.d_page_straightened"))
    grid: Grid | None = find_grid(rgb)
    if grid is None or grid.rows > MAX_SQUARES or grid.cols > MAX_SQUARES:
        return None
    rgb = flatten_light(rgb, grid)
    cells = cut_cells(rgb, grid, crop_side(grid.rows * grid.cols))
    grouping = group_cells(cells.lab)
    groups = len(grouping.representatives)
    if groups == 0:
        return None
    if groups > len(SYMBOLS):
        return None

    palette: list[EngineDPaletteEntry] = []
    for index, (row, col) in enumerate(grouping.representatives):
        if grouping.colour_chart:
            colour = _lab_to_hex(grouping.fills[index])
            name = f"Colour {index + 1}"
        else:
            colour = PLACEHOLDERS[index % len(PLACEHOLDERS)]
            name = f"Symbol {index + 1}"
        palette.append(
            EngineDPaletteEntry(
                code="",
                name=name,
                rgb_hex=colour,
                symbol_key=SYMBOLS[index].char,
                symbol_svg=_symbol_svg(rgb, cells.boxes[row, col]),
            )
        )

    matched = _apply_key(rgb, grid, cells, grouping, palette, more_keys)

    flat_labels = grouping.labels.ravel().tolist()
    unsure = np.flatnonzero(grouping.unsure.ravel()).tolist()
    total = grid.rows * grid.cols
    sure_share = 1 - len(unsure) / total
    confidence = round(float(max(0.0, min(1.0, sure_share * (0.5 + 0.5 * grid.regularity)))), 3)
    warnings.append(
        DetectionWarning(
            code="detection.d_summary",
            params={"rows": grid.rows, "columns": grid.cols, "groups": groups},
        )
    )
    pitch = (grid.xs[-1] - grid.xs[0]) / grid.cols
    if pitch < SMALL_SQUARE_PX:
        warnings.append(
            DetectionWarning(code="detection.d_small_squares", params={"pixels": int(pitch)})
        )
    if matched:
        warnings.append(
            DetectionWarning(
                code="detection.d_key_read", params={"matched": matched, "groups": groups}
            )
        )
    if matched < groups:
        warnings.append(
            DetectionWarning(
                code="detection.d_symbols_need_threads"
                if not grouping.colour_chart
                else "detection.d_colours_need_threads"
            )
        )
    if unsure:
        warnings.append(DetectionWarning(code="detection.d_unsure", params={"count": len(unsure)}))
    return EngineDResult(
        columns=grid.cols,
        rows=grid.rows,
        cells=flat_labels,
        palette=palette,
        confidence=confidence,
        warnings=warnings,
        uncertain_cells=unsure,
        seconds=round(time.monotonic() - started, 2),
        picture=rgb,
        corners=grid_corners(grid),
    )


def _apply_key(
    rgb: NDArray[np.uint8],
    grid: Grid,
    cells: Cells,
    grouping: Grouping,
    palette: list[EngineDPaletteEntry],
    more_keys: Iterable[NDArray[np.uint8]] = (),
) -> int:
    """Fill in thread numbers from the chart's key, where it's in the picture (ADR
    0022). Returns how many groups got one. Reading the key never stops the import."""
    try:
        legend = read_legend(rgb, grid, cells, grouping, more_keys)
    except (RuntimeError, ValueError, OSError, ImageError, cv2.error):
        return 0
    for index, row in legend.matches.items():
        entry = palette[index]
        entry.code, entry.name, entry.rgb_hex = row.code, row.name, row.hex
    return len(legend.matches)


MORE_KEY_PAGES = 6
"""Pages after the first of a scanned PDF that are searched for the key."""


def _other_pages(path: Path) -> Iterator[NDArray[np.uint8]]:
    """A scanned PDF's later pages, rendered one at a time as the key search needs."""
    import pymupdf

    with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
        count = doc.page_count
    for number in range(2, min(count, MORE_KEY_PAGES + 1) + 1):
        yield _render_pdf_page(path, number)


def _render_pdf_page(path: Path, page_number: int = 1) -> NDArray[np.uint8]:
    import pymupdf

    with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
        page = doc[page_number - 1]
        zoom = PDF_DPI / 72
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)  # type: ignore[no-untyped-call]
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    image.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    return np.asarray(image, dtype=np.uint8)


def is_scanned_pdf(path: Path) -> bool:
    """A PDF whose first page has no text and hardly any drawn lines: a scan or photo
    saved as PDF, which only engine D can read."""
    import pymupdf

    try:
        with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
            page = doc[0]
            return not page.get_text().strip() and len(page.get_drawings()) < 20
    except (RuntimeError, ValueError, IndexError):
        return False


def detect_engine_d(
    path: Path, kind: str, key_photos: Sequence[Path] = ()
) -> EngineDResult | None:
    """``kind``: "image" or "pdf" (an image-only PDF: its first page is rendered, and
    its later pages are searched for the key). ``key_photos``: pictures of the key on
    its own, searched first."""
    try:
        rgb = _render_pdf_page(path) if kind == "pdf" else _load_picture(path)
    except (ImageError, OSError, ValueError, RuntimeError):
        return None
    more_keys = itertools.chain(
        (_load_picture(photo) for photo in key_photos),
        _other_pages(path) if kind == "pdf" else (),
    )
    return detect_engine_d_image(rgb, more_keys)


def _load_picture(path: Path) -> NDArray[np.uint8]:
    return np.asarray(load_rgb(path.read_bytes(), long_side=LONG_SIDE), dtype=np.uint8)

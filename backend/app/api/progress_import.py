"""StitchHaven progress import routes (phase 0.8, addendum §7, ADR 0014).

- ``GET /api/progress-import/sources``: the importers, and which are ready.
- ``POST /api/patterns/{id}/progress-import/picture``: find finished squares in a
  screenshot or a photo of a highlighted paper chart. Nothing is saved: the app shows
  the result for checking, then sends it as one progress change labelled
  ``import:<source>`` (``POST /patterns/{id}/progress`` with ``source``), which isn't
  counted as today's stitching and can be undone in one step.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Depends, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.patterns import _get_pattern
from app.codec import decode_uint16_layer
from app.config import get_settings
from app.create.image import ImageError, load_rgb
from app.create.lab import srgb8_to_lab
from app.db import get_session
from app.http import api_error
from app.progress_import.detect import detect_paper, detect_screenshot, suggest_shift
from app.progress_import.geometry import Corners, GeometryError, sample_cells
from app.progress_import.pattern_keeper import PatternKeeperError, read_pk_progress
from app.progress_import.sources import SOURCES

router = APIRouter(tags=["progress-import"])

LONG_SIDE = 4096
MAX_CELLS = 1000 * 1000


class SourceOut(BaseModel):
    id: str
    kind: Literal["picture", "file"]
    available: bool


class PictureResultOut(BaseModel):
    rows: int
    cols: int
    first_row: int
    first_col: int
    done: str
    """Base64 bitmap, one bit per square of the marked area, row by row (bit 0 of byte 0
    is the top-left square), same packing as progress bitmaps."""
    unsure: str
    found: int
    unsure_count: int
    suggested_shift_rows: int
    suggested_shift_cols: int


class FileResultOut(PictureResultOut):
    unmarked: int
    """Squares marked then unmarked again in the other app: left alone."""
    first_stitched: str | None
    last_stitched: str | None
    other_parts: bool
    """The file has parts StitchHaven doesn't read yet (e.g. partial stitches)."""


def _day(moment: dt.datetime | None) -> str | None:
    return moment.date().isoformat() if moment is not None else None


def _pack(mask: np.ndarray) -> str:
    bits = np.packbits(mask.ravel().astype(np.uint8), bitorder="little")
    return base64.b64encode(bits.tobytes()).decode("ascii")


@router.get(
    "/progress-import/sources",
    response_model=list[SourceOut],
    summary="Importers for progress from other apps",
)
def list_sources() -> list[SourceOut]:
    return [SourceOut(id=s.id, kind=s.kind, available=s.available) for s in SOURCES]


@router.post(
    "/patterns/{pattern_id}/progress-import/picture",
    response_model=PictureResultOut,
    summary="Find finished squares in a screenshot or a highlighted paper chart",
)
async def import_picture(
    pattern_id: str,
    file: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    source: Annotated[Literal["screenshot", "paper"], Form()],
    corners: Annotated[str, Form(description="JSON [[x, y] × 4], fractions, TL TR BR BL")],
    first_row: Annotated[int, Form(ge=0)] = 0,
    first_col: Annotated[int, Form(ge=0)] = 0,
    rows: Annotated[int | None, Form(ge=1)] = None,
    cols: Annotated[int | None, Form(ge=1)] = None,
) -> PictureResultOut:
    pattern = _get_pattern(session, pattern_id)
    if pattern.grid is None:
        raise api_error(404, "pattern_grid_not_found")
    rows = rows if rows is not None else pattern.height - first_row
    cols = cols if cols is not None else pattern.width - first_col
    if (
        first_row + rows > pattern.height
        or first_col + cols > pattern.width
        or rows < 1
        or cols < 1
    ):
        raise api_error(400, "progress_import_area_outside_chart")
    try:
        parsed = json.loads(corners)
        corner_points: Corners = tuple(  # type: ignore[assignment]
            (float(point[0]), float(point[1])) for point in parsed
        )
        if len(corner_points) != 4:
            raise ValueError
    except (ValueError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise api_error(400, "progress_import_bad_corners") from exc

    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
    try:
        image = load_rgb(data, long_side=LONG_SIDE)
    except ImageError as exc:
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc

    pixels = np.asarray(image, dtype=np.uint8)
    per_side = 5 if rows * cols <= 250_000 else 3
    try:
        samples = srgb8_to_lab(sample_cells(pixels, corner_points, rows, cols, per_side))
    except GeometryError as exc:
        raise api_error(400, "progress_import_bad_corners", message=str(exc)) from exc

    full = np.array(decode_uint16_layer(pattern.grid.layer_full), dtype=np.int64)
    full = full.reshape(pattern.height, pattern.width)
    area = full[first_row : first_row + rows, first_col : first_col + cols]
    active = area > 0
    if not active.any():
        raise api_error(400, "progress_import_area_empty")
    if source == "screenshot":
        detection = detect_screenshot(samples, active)
        colours = np.full((256, 3), np.nan)
        for entry in pattern.palette_entries:
            colours[entry.index_in_grid] = srgb8_to_lab(
                np.array([int(entry.rgb_hex[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.uint8)
            )
        chart_lab = colours[np.clip(full, 0, 255)]
        shift = suggest_shift(detection, chart_lab, first_row, first_col)
    else:
        detection = detect_paper(samples, active)
        shift = (0, 0)
    return PictureResultOut(
        rows=rows,
        cols=cols,
        first_row=first_row,
        first_col=first_col,
        done=_pack(detection.done),
        unsure=_pack(detection.unsure),
        found=int(detection.done.sum()),
        unsure_count=int(detection.unsure.sum()),
        suggested_shift_rows=shift[0],
        suggested_shift_cols=shift[1],
    )


@router.post(
    "/patterns/{pattern_id}/progress-import/file",
    response_model=FileResultOut,
    summary="Read another app's progress export (Pattern Keeper)",
)
async def import_file(
    pattern_id: str,
    file: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    source: Annotated[Literal["pattern-keeper"], Form()],
) -> FileResultOut:
    pattern = _get_pattern(session, pattern_id)
    if pattern.grid is None:
        raise api_error(404, "pattern_grid_not_found")
    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
    try:
        progress = read_pk_progress(data)
    except PatternKeeperError as exc:
        raise api_error(400, "progress_import_file_unreadable", message=str(exc)) from exc
    squares = pattern.width * pattern.height
    if progress.done.size != squares:
        raise api_error(
            400,
            "progress_import_file_size_mismatch",
            file_squares=int(progress.done.size),
            chart_squares=squares,
        )
    done = progress.done.reshape(pattern.height, pattern.width)
    return FileResultOut(
        rows=pattern.height,
        cols=pattern.width,
        first_row=0,
        first_col=0,
        done=_pack(done),
        unsure=_pack(np.zeros_like(done)),
        found=int(done.sum()),
        unsure_count=0,
        suggested_shift_rows=0,
        suggested_shift_cols=0,
        unmarked=progress.unmarked,
        first_stitched=_day(progress.first_stitched),
        last_stitched=_day(progress.last_stitched),
        other_parts=progress.has_other_parts,
    )

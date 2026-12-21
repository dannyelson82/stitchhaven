"""StitchHaven: a photo chart from several photos (ADR 0024).

- ``POST /api/imports/{job_id}/parts``: photos of the chart's other parts. They're
  read with the first photo (or every page of a scanned PDF), joined into one chart,
  and the import's grid, palette and symbol gallery are replaced by the joined chart.
- ``GET /api/imports/{job_id}/parts``: where each photo sits in the chart, with a
  small picture of it, so the user can see the seams.
- ``PUT /api/imports/{job_id}/parts/{number}``: move a photo to another square (a join
  that's off, or pages that don't overlap). The chart is joined again from what was
  read; the photos aren't read again.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Depends, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.imports import (
    _ALLOWED_TYPES,
    _compute_preview,
    _get_job,
    _job_dir,
    _require_editable,
    _result_of,
    _save_result,
    _source_path,
)
from app.config import get_settings
from app.db import get_session
from app.engine_d import gallery
from app.engine_d import parts as engine_parts
from app.engine_d.detect import _load_picture, _render_pdf_page
from app.engine_d.join import Placement, merge
from app.http import api_error

router = APIRouter(prefix="/imports", tags=["import"])

MAX_PAGES = engine_parts.MAX_PHOTOS
THUMB_PX = 160


class PhotoPartOut(BaseModel):
    number: int
    """1-based, in the order the photos were given (the first photo is 1)."""
    row: int
    col: int
    rows: int
    columns: int
    joined: bool
    """False: this photo overlaps no other clearly and was set aside, or the user
    hasn't placed it yet."""
    thumbnail: str
    """The photo's grid, straightened, as a small PNG data URI."""


class PhotoPartsOut(BaseModel):
    rows: int
    columns: int
    parts: list[PhotoPartOut]
    skipped: list[int]
    """Photos (1-based) where no chart grid was found."""


class MoveIn(BaseModel):
    row: int = Field(ge=-1000, le=2000)
    col: int = Field(ge=-1000, le=2000)


def _thumbnail(picture: np.ndarray[Any, Any]) -> str:
    image = Image.fromarray(picture)
    image.thumbnail((THUMB_PX, THUMB_PX), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _out(job_dir: Path, saved: engine_parts.Saved) -> PhotoPartsOut:
    pictures = engine_parts.load_pictures(job_dir, len(saved.parts))
    rows = max(p.row + part.shape[0] for p, part in zip(saved.placements, saved.parts, strict=True))
    cols = max(p.col + part.shape[1] for p, part in zip(saved.placements, saved.parts, strict=True))
    return PhotoPartsOut(
        rows=rows,
        columns=cols,
        parts=[
            PhotoPartOut(
                number=n + 1,
                row=p.row,
                col=p.col,
                rows=part.shape[0],
                columns=part.shape[1],
                joined=p.joined,
                thumbnail=_thumbnail(picture),
            )
            for n, (p, part, picture) in enumerate(
                zip(saved.placements, saved.parts, pictures, strict=True)
            )
        ],
        skipped=[n + 1 for n in saved.skipped],
    )


def _palette_keys(result: dict[str, Any]) -> list[str]:
    return [entry.get("symbol_key", "") for entry in result["config"].get("palette") or []]


@router.post(
    "/{job_id}/parts",
    response_model=PhotoPartsOut,
    summary="Add photos of the chart's other parts and join them into one chart",
)
async def add_part_photos(
    job_id: str,
    photos: list[UploadFile],
    session: Annotated[Session, Depends(get_session)],
) -> PhotoPartsOut:
    job = _get_job(session, job_id)
    _require_editable(job)
    result = _result_of(job)
    if (result.get("detection") or {}).get("grid_type") != "D":
        raise api_error(400, "import_parts_need_photo_chart")

    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    job_dir = _job_dir(settings, job.id)
    for old in job_dir.glob("part-*"):
        old.unlink()
    added: list[Path] = []
    for number, photo in enumerate(photos[: engine_parts.MAX_PHOTOS - 1], start=2):
        ext, kind = _ALLOWED_TYPES.get(photo.content_type or "", ("", ""))
        if kind != "image":
            raise api_error(400, "import_unsupported_file_type")
        data = await photo.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
        path = job_dir / f"part-{number}.{ext}"
        path.write_bytes(data)
        added.append(path)
    source = _source_path(settings, job, result)
    is_pdf = result.get("source_ext") == "pdf"
    if not added and not (is_pdf and result.get("page_count", 1) > 1):
        raise api_error(400, "import_parts_no_photos")

    def read() -> engine_parts.PartsResult | None:
        if is_pdf:
            pages = [
                _render_pdf_page(source, n)
                for n in range(1, min(result.get("page_count", 1), MAX_PAGES) + 1)
            ]
        else:
            pages = [_load_picture(source)]
        pictures = pages + [_load_picture(path) for path in added]
        return engine_parts.detect_parts_images(pictures[: engine_parts.MAX_PHOTOS])

    joined = await run_in_threadpool(read)
    if joined is None:
        raise api_error(400, "import_parts_unreadable")

    config = result["config"]
    detected = joined.result
    config["columns"], config["rows"] = detected.columns, detected.rows
    config["detected_cells"] = detected.cells
    config["uncertain_cells"] = detected.uncertain_cells or None
    config["fills"] = []
    config["palette"] = [
        {
            "code": entry.code,
            "name": entry.name,
            "rgb_hex": entry.rgb_hex,
            "symbol_key": entry.symbol_key,
            "blend_code": None,
            "symbol_svg": entry.symbol_svg,
        }
        for entry in detected.palette
    ]
    result["preview"] = _compute_preview(config)
    result["detection"] = {
        "grid_type": "D",
        "confidence": detected.confidence,
        "warnings": [warning.model_dump() for warning in detected.warnings],
    }
    result["photo_parts"] = {"symbols": _palette_keys(result)}
    gallery.save_result(job_dir, detected)
    engine_parts.save(job_dir, joined)
    _save_result(job, result)
    session.commit()
    saved = engine_parts.load(job_dir)
    assert saved is not None
    return _out(job_dir, saved)


@router.get(
    "/{job_id}/parts",
    response_model=PhotoPartsOut,
    summary="Where each photo sits in the joined chart",
)
def get_part_photos(
    job_id: str, session: Annotated[Session, Depends(get_session)]
) -> PhotoPartsOut:
    job = _get_job(session, job_id)
    job_dir = _job_dir(get_settings(), job.id)
    saved = engine_parts.load(job_dir)
    if saved is None:
        raise api_error(404, "import_parts_not_found")
    return _out(job_dir, saved)


@router.put(
    "/{job_id}/parts/{number}",
    response_model=PhotoPartsOut,
    summary="Move one photo of the chart to another square",
)
def move_part_photo(
    job_id: str,
    number: int,
    body: MoveIn,
    session: Annotated[Session, Depends(get_session)],
) -> PhotoPartsOut:
    job = _get_job(session, job_id)
    _require_editable(job)
    result = _result_of(job)
    job_dir = _job_dir(get_settings(), job.id)
    saved = engine_parts.load(job_dir)
    if saved is None:
        raise api_error(404, "import_parts_not_found")
    if not 1 <= number <= len(saved.parts):
        raise api_error(404, "import_parts_not_found")
    if _palette_keys(result) != (result.get("photo_parts") or {}).get("symbols"):
        # Groups were merged or split since: joining again would undo that.
        raise api_error(400, "import_parts_groups_changed")

    placements = list(saved.placements)
    placements[number - 1] = Placement(body.row, body.col, True)
    placements = engine_parts.normalised(placements)
    joined = merge(saved.parts, placements)
    pictures = engine_parts.load_pictures(job_dir, len(saved.parts))
    picture = engine_parts.compose(pictures, placements, joined, saved.px)
    rows, cols = joined.labels.shape
    gallery.save(job_dir, picture, engine_parts.even_corners(rows, cols, saved.px))
    saved.placements = placements
    engine_parts.save_layout(job_dir, saved)

    config = result["config"]
    config["columns"], config["rows"] = cols, rows
    config["detected_cells"] = joined.labels.ravel().tolist()
    config["uncertain_cells"] = np.flatnonzero(joined.unsure.ravel()).tolist() or None
    config["fills"] = []
    result["preview"] = _compute_preview(config)
    _save_result(job, result)
    session.commit()
    return _out(job_dir, saved)

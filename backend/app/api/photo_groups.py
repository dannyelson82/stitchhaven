"""StitchHaven: the symbol gallery of a photo import (ADR 0023).

- ``GET /api/imports/{job_id}/groups``: each palette row's squares, with samples from
  the picture.
- ``POST /api/imports/{job_id}/groups/merge``: one group's squares join another and its
  palette row goes (painted areas follow).
- ``POST /api/imports/{job_id}/groups/{index}/split``: a group holding two symbols or
  colours is divided; the new half gets a palette row of its own, with no thread
  number yet.

All of it changes only the import being checked; nothing is a chart until it's saved.
"""

from __future__ import annotations

from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.imports import (
    _compute_preview,
    _get_job,
    _job_dir,
    _job_out,
    _require_editable,
    _result_of,
    _save_result,
)
from app.config import get_settings
from app.db import get_session
from app.engine_d import gallery
from app.engine_d.detect import PLACEHOLDERS, _lab_to_hex, _symbol_svg
from app.http import api_error
from app.models import ImportJob
from app.schemas import ImportJobOut
from app.symbols import SYMBOLS

router = APIRouter(prefix="/imports", tags=["import"])


class GroupOut(BaseModel):
    index: int
    """Palette row, from 1."""
    count: int
    samples: str
    """PNG data URI: a strip of squares from the picture ('' when none)."""


class GroupsOut(BaseModel):
    available: bool
    """False when the picture wasn't kept (an import read before the gallery)."""
    groups: list[GroupOut]


class MergeIn(BaseModel):
    source: int = Field(ge=1)
    into: int = Field(ge=1)


def _photo_job(session: Session, job_id: str) -> tuple[ImportJob, dict[str, Any], list[int]]:
    job = _get_job(session, job_id)
    result = _result_of(job)
    if (result.get("detection") or {}).get("grid_type") != "D":
        raise api_error(400, "import_gallery_unavailable")
    cells = result["config"].get("detected_cells")
    if not cells or not result["config"].get("palette"):
        raise api_error(400, "import_config_incomplete")
    return job, result, cells


def _members(cells: list[int], index: int) -> np.ndarray[Any, np.dtype[np.int64]]:
    return np.flatnonzero(np.asarray(cells, dtype=np.int64) == index)


@router.get("/{job_id}/groups", response_model=GroupsOut, summary="The symbol gallery")
async def list_groups(job_id: str, session: Annotated[Session, Depends(get_session)]) -> GroupsOut:
    job, result, cells = _photo_job(session, job_id)
    saved = gallery.load(_job_dir(get_settings(), job.id))
    palette = result["config"]["palette"]
    if saved is None:
        return GroupsOut(available=False, groups=[])
    rgb, corners = saved

    def build() -> list[GroupOut]:
        return [
            GroupOut(
                index=index,
                count=int(members.size),
                samples=gallery.samples(rgb, corners, members),
            )
            for index in range(1, len(palette) + 1)
            for members in [_members(cells, index)]
        ]

    return GroupsOut(available=True, groups=await run_in_threadpool(build))


def _finish(job: ImportJob, result: dict[str, Any], session: Session) -> ImportJobOut:
    result["preview"] = _compute_preview(result["config"])
    _save_result(job, result)
    session.commit()
    return _job_out(job)


@router.post(
    "/{job_id}/groups/merge",
    response_model=ImportJobOut,
    summary="Merge one symbol group into another",
)
def merge_groups(
    job_id: str, payload: MergeIn, session: Annotated[Session, Depends(get_session)]
) -> ImportJobOut:
    job, result, cells = _photo_job(session, job_id)
    _require_editable(job)
    config = result["config"]
    palette = config["palette"]
    source, into = payload.source, payload.into
    if source == into or source > len(palette) or into > len(palette):
        raise api_error(400, "import_group_not_found")
    config["detected_cells"] = gallery.merge(cells, source, into)
    for fill in config.get("fills") or []:
        fill["palette_index"] = gallery.renumber_after_removal(fill["palette_index"], source, into)
    kept = palette[into - 1]
    gone = palette.pop(source - 1)
    if not kept.get("code") and gone.get("code"):
        # The row that stays takes the thread number if only the other one had it.
        kept.update(code=gone["code"], name=gone["name"], rgb_hex=gone["rgb_hex"])
    return _finish(job, result, session)


@router.post(
    "/{job_id}/groups/{index}/split",
    response_model=ImportJobOut,
    summary="Split a symbol group that holds two symbols or colours",
)
async def split_group(
    job_id: str, index: int, session: Annotated[Session, Depends(get_session)]
) -> ImportJobOut:
    job, result, cells = _photo_job(session, job_id)
    _require_editable(job)
    palette = result["config"]["palette"]
    if not 1 <= index <= len(palette):
        raise api_error(400, "import_group_not_found")
    saved = gallery.load(_job_dir(get_settings(), job.id))
    if saved is None:
        raise api_error(400, "import_gallery_unavailable")
    rgb, corners = saved
    halves = await run_in_threadpool(gallery.split, rgb, corners, _members(cells, index))
    used = {entry.get("symbol_key") for entry in palette}
    symbol = next((s.char for s in SYMBOLS if s.char not in used), None)
    if halves is None or symbol is None:
        raise api_error(400, "import_group_cannot_split")

    number = len(palette) + 1
    cells = list(cells)
    for square in halves.moved.tolist():
        cells[square] = number
    result["config"]["detected_cells"] = cells
    taken = {entry.get("rgb_hex") for entry in palette}
    if palette[index - 1].get("rgb_hex") in PLACEHOLDERS:
        # A symbol chart: the picture's colours are only ink and paper.
        colour = next((c for c in PLACEHOLDERS if c not in taken), PLACEHOLDERS[0])
    else:
        colour = _lab_to_hex(halves.colour)
    palette.append(
        {
            "code": "",
            "name": f"{'Symbol' if colour in PLACEHOLDERS else 'Colour'} {number}",
            "rgb_hex": colour,
            "symbol_key": symbol,
            "symbol_svg": _symbol_svg(rgb, gallery.box(corners, int(halves.moved[0]))),
        }
    )
    return _finish(job, result, session)

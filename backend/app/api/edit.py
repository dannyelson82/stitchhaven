"""StitchHaven: save a chart edited by hand (phase 0.7, ADR 0012)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import audit
from app.api.patterns import _get_pattern
from app.auth.deps import UserDep
from app.chart_edit import EditThread, apply_edit
from app.db import get_session
from app.formats.chart import ChartData, ChartError
from app.http import api_error
from app.symbol_memory import remember
from app.symbols import MAX_SYMBOLS

router = APIRouter(tags=["edit"])
SessionDep = Annotated[Session, Depends(get_session)]
MAX_COLOURS = MAX_SYMBOLS  # one StitchHaven symbol each


class EditThreadIn(BaseModel):
    brand: str = Field(default="DMC", max_length=32)
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(default="", max_length=200)
    rgb_hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    strands_full: int | None = Field(default=None, ge=1, le=6)
    strands_back: int | None = Field(default=None, ge=1, le=6)
    blend_brand: str | None = Field(default=None, max_length=32)
    blend_code: str | None = Field(default=None, max_length=32)
    blend_strands: int | None = Field(default=None, ge=1, le=6)
    symbol: str | None = Field(default=None, min_length=1, max_length=8)


class LineIn(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float
    palette_index: int = Field(ge=1)


class KnotIn(BaseModel):
    x: float
    y: float
    palette_index: int = Field(ge=1)


class ChartEditIn(BaseModel):
    palette: list[EditThreadIn] = Field(min_length=1, max_length=MAX_COLOURS)
    full: list[int]
    half: list[int] | None = None
    half_dir: list[int] | None = None
    slots: list[int] | None = None
    backstitch: list[LineIn] = Field(default_factory=list, max_length=100_000)
    knots: list[KnotIn] = Field(default_factory=list, max_length=100_000)
    dry_run: bool = False
    remember_symbols: bool = Field(
        default=False, description='"Remember my symbols": save these choices for new charts.'
    )


class ChartEditOut(BaseModel):
    changed_squares: int
    progress_lost: int = Field(description="Marked stitches that will be (or were) cleared.")
    saved: bool
    symbol_clashes: list[tuple[str, str]] = Field(
        default_factory=list, description="Look-alike threads whose symbols share a shape."
    )


@router.put(
    "/patterns/{pattern_id}/chart",
    response_model=ChartEditOut,
    summary="Save a chart edited by hand (dry_run: just count what changes)",
)
def save_edit(
    pattern_id: str, body: ChartEditIn, session: SessionDep, principal: UserDep
) -> ChartEditOut:
    pattern = _get_pattern(session, pattern_id)
    if pattern.grid is None or pattern.progress is None:
        raise api_error(404, "pattern_grid_not_found")
    chart = ChartData(
        width=pattern.width,
        height=pattern.height,
        name=pattern.name,
        palette=[],
        full=body.full,
        half=body.half,
        half_dir=body.half_dir,
        slots=body.slots,
        backstitch=[line.model_dump() for line in body.backstitch],
        knots=[knot.model_dump() for knot in body.knots],
    )
    palette = [EditThread(**thread.model_dump()) for thread in body.palette]
    if len({t.key for t in palette}) != len(palette):
        raise api_error(400, "chart_edit_invalid", reason="A thread is in the key twice.")
    try:
        result = apply_edit(session, pattern, palette, chart, dry_run=body.dry_run)
    except ChartError as error:
        raise api_error(400, "chart_edit_invalid", reason=str(error)) from error
    if not body.dry_run:
        if body.remember_symbols:
            for thread, symbol in zip(palette, result.symbols, strict=True):
                remember(session, principal.user_id, thread.brand, thread.code, symbol)
        audit.record(
            session,
            principal.actor,
            "pattern.edited",
            pattern_id,
            {"changed": result.changed_squares, "progress_lost": result.progress_lost},
        )
        session.commit()
    return ChartEditOut(
        changed_squares=result.changed_squares,
        progress_lost=result.progress_lost,
        saved=not body.dry_run,
        symbol_clashes=result.symbol_clashes,
    )

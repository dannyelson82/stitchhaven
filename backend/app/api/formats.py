"""StitchHaven: chart files in and out (phase 0.3).

- ``POST /api/charts/import``: an OXS, PCStitch ``.pat``, Pattern Maker
  ``.xsd`` or ``.stitchhaven`` file becomes a new pattern straight away —
  these formats are exact, so there's nothing to detect or guess; anything
  skipped is returned as ``warnings``.
- ``GET /api/patterns/{id}/export/oxs``: the chart as OXS.
- ``GET /api/patterns/{id}/export/stitchhaven``: chart, progress and history.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.auth.deps import UserDep
from app.chart_parts import PartError, add_part
from app.config import Settings, get_settings
from app.db import get_session
from app.formats.chart import ChartData, ChartError, load_chart, persist_chart
from app.formats.oxs import parse_oxs, write_oxs
from app.formats.pat import parse_pat
from app.formats.xsd import parse_xsd
from app.http import api_error, content_disposition
from app.models import Pattern, ProgressEvent
from app.models_stitch import ChartSource
from app.stitchhaven_file import (
    StitchHavenFileError,
    build_stitchhaven_file,
    import_stitchhaven_file,
)

router = APIRouter(tags=["formats"])


class ChartImportOut(BaseModel):
    pattern_id: str
    name: str
    width: int
    height: int
    colours: int
    warnings: list[str]


Reader = Callable[[bytes, str], ChartData]


def _reader(filename: str) -> Reader | None:
    suffix = PurePath(filename).suffix.lower()
    if suffix in (".oxs", ".xml"):
        return parse_oxs
    if suffix == ".pat":
        return parse_pat
    if suffix == ".xsd":
        return parse_xsd
    return None


@router.post(
    "/charts/import",
    response_model=ChartImportOut,
    summary="Import a chart file (OXS, PCStitch 7, Pattern Maker, .stitchhaven)",
)
async def import_chart_file(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    principal: UserDep,
    file: UploadFile,
) -> ChartImportOut:
    filename = file.filename or "chart"
    suffix = PurePath(filename).suffix.lower()
    reader = _reader(filename)
    if reader is None and suffix != ".stitchhaven":
        raise api_error(400, "chart_format_unsupported")
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > max_bytes:
            raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
    if reader is None:
        return _import_stitchhaven(session, principal.actor, filename, bytes(data))
    try:
        chart: ChartData = reader(bytes(data), PurePath(filename).stem)
        pattern_id = persist_chart(
            session,
            chart,
            source_filename=filename[:255],
            source_sha256=hashlib.sha256(data).hexdigest(),
        )
    except ChartError as error:
        raise api_error(400, "chart_file_invalid", reason=str(error)) from error
    audit.record(session, principal.actor, "chart.imported", pattern_id, {"file": filename})
    session.commit()
    return ChartImportOut(
        pattern_id=pattern_id,
        name=chart.name,
        width=chart.width,
        height=chart.height,
        colours=len(chart.palette),
        warnings=chart.warnings,
    )


def _import_stitchhaven(session: Session, actor: str, filename: str, data: bytes) -> ChartImportOut:
    try:
        pattern = import_stitchhaven_file(session, data, owner_id=None)
    except StitchHavenFileError as error:
        raise api_error(
            400, "chart_file_invalid", reason=f"This file can't be opened: {error}."
        ) from error
    audit.record(session, actor, "chart.imported", pattern.id, {"file": filename})
    session.commit()
    return ChartImportOut(
        pattern_id=pattern.id,
        name=pattern.name,
        width=pattern.width,
        height=pattern.height,
        colours=len(pattern.palette_entries),
        warnings=[],
    )


@router.get(
    "/patterns/{pattern_id}/export/stitchhaven",
    summary="Export a chart with progress and history (.stitchhaven)",
    response_class=Response,
)
def export_stitchhaven(
    pattern_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    pattern = session.get(Pattern, pattern_id)
    if pattern is None:
        raise api_error(404, "pattern_not_found")
    events = list(
        session.execute(
            select(ProgressEvent)
            .where(ProgressEvent.pattern_id == pattern_id)
            .order_by(ProgressEvent.id)
        ).scalars()
    )
    return Response(
        content=build_stitchhaven_file(pattern, events, settings.app_version),
        media_type="application/zip",
        headers={"Content-Disposition": content_disposition(f"{pattern.name}.stitchhaven")},
    )


@router.get(
    "/patterns/{pattern_id}/export/oxs",
    summary="Export a chart as OXS",
    response_class=Response,
)
def export_oxs(
    pattern_id: str,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    chart = load_chart(session, pattern_id)
    if chart is None:
        raise api_error(404, "pattern_not_found")
    return Response(
        content=write_oxs(chart, settings.app_version),
        media_type="application/xml",
        headers={"Content-Disposition": content_disposition(f"{chart.name}.oxs")},
    )


class AddPartIn(BaseModel):
    part_id: str = Field(description="A chart imported on its own, to merge in and remove.")
    x: int = Field(ge=0, le=999, description="Column of the part's left edge (0 = first).")
    y: int = Field(ge=0, le=999, description="Row of the part's top edge (0 = first).")


class AddPartOut(BaseModel):
    part_number: int
    width: int
    height: int
    added_cells: int
    conflicts: int = Field(description="Overlapping squares where the main chart was kept.")
    new_threads: int


class ChartSourceOut(BaseModel):
    filename: str
    part_number: int
    x: int
    y: int
    width: int
    height: int
    added_at: datetime


@router.post(
    "/patterns/{pattern_id}/parts",
    response_model=AddPartOut,
    summary="Add another imported chart as a part (multi-file charts, stitch-alongs)",
)
def add_chart_part(
    pattern_id: str,
    body: AddPartIn,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> AddPartOut:
    target = session.get(Pattern, pattern_id)
    part = session.get(Pattern, body.part_id)
    if target is None or part is None:
        raise api_error(404, "pattern_not_found")
    try:
        result = add_part(session, target, part, body.x, body.y)
    except PartError as error:
        raise api_error(400, "chart_part_invalid", reason=str(error)) from error
    audit.record(
        session,
        principal.actor,
        "chart.part_added",
        pattern_id,
        {"part": body.part_id, "x": body.x, "y": body.y, "number": result.part_number},
    )
    session.commit()
    return AddPartOut(**result.__dict__)


@router.get(
    "/patterns/{pattern_id}/sources",
    response_model=list[ChartSourceOut],
    summary="The files a chart was built from",
)
def list_chart_sources(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> list[ChartSourceOut]:
    if session.get(Pattern, pattern_id) is None:
        raise api_error(404, "pattern_not_found")
    rows = session.execute(
        select(ChartSource)
        .where(ChartSource.pattern_id == pattern_id)
        .order_by(ChartSource.part_number)
    ).scalars()
    return [
        ChartSourceOut(
            filename=r.filename,
            part_number=r.part_number,
            x=r.area_x,
            y=r.area_y,
            width=r.area_width,
            height=r.area_height,
            added_at=r.added_at.replace(tzinfo=r.added_at.tzinfo or UTC),
        )
        for r in rows
    ]

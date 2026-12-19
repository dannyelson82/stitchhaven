"""StitchHaven: chart files in and out (phase 0.3).

- ``POST /api/charts/import``: an OXS (and later XSD/PAT) file becomes a new
  pattern straight away — these formats are exact, so there's nothing to
  detect or guess; anything skipped is returned as ``warnings``.
- ``GET /api/patterns/{id}/export/oxs``: the chart as OXS.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import audit
from app.auth.deps import UserDep
from app.config import Settings, get_settings
from app.db import get_session
from app.formats.chart import ChartData, ChartError, load_chart, persist_chart
from app.formats.oxs import parse_oxs, write_oxs
from app.formats.pat import parse_pat
from app.formats.xsd import parse_xsd
from app.http import api_error, content_disposition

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
    summary="Import an OXS, PCStitch 7 or Pattern Maker chart file",
)
async def import_chart_file(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    principal: UserDep,
    file: UploadFile,
) -> ChartImportOut:
    filename = file.filename or "chart"
    reader = _reader(filename)
    if reader is None:
        raise api_error(400, "chart_format_unsupported")
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > max_bytes:
            raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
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

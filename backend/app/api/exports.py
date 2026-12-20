"""StitchHaven: chart downloads (addendum §6, ADR 0012).

Pattern Keeper PDF, print PDF, PNG picture and CSV thread list. OXS and .stitchhaven are
in ``app/api/formats.py``. Only your own charts (``app/ownership.py``).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import UserDep
from app.db import get_session
from app.exports.chart_pdf import PdfOptions, chart_pdf
from app.exports.common import thread_rows
from app.exports.images import chart_png, thread_csv
from app.formats.chart import ChartData, load_chart
from app.http import api_error, content_disposition
from app.models import Pattern
from app.models_stitch import SymbolMemory, UserSetting

router = APIRouter(tags=["exports"])
SessionDep = Annotated[Session, Depends(get_session)]


def _chart(session: Session, pattern_id: str) -> tuple[ChartData, Pattern]:
    chart = load_chart(session, pattern_id)
    pattern = session.get(Pattern, pattern_id)
    if chart is None or pattern is None:
        raise api_error(404, "pattern_not_found")
    return chart, pattern


def _remembered(session: Session, owner_id: str) -> dict[str, str]:
    rows = session.scalars(select(SymbolMemory).where(SymbolMemory.owner_id == owner_id))
    return {f"{row.brand} {row.code}": row.symbol for row in rows}


def _waste(session: Session, owner_id: str) -> float:
    value = session.scalar(
        select(UserSetting.value).where(
            UserSetting.owner_id == owner_id, UserSetting.key == "waste_percent"
        )
    )
    try:
        return float(value) if value is not None else 20.0
    except ValueError:
        return 20.0


def _fabric(pattern: Pattern) -> str | None:
    parts = [p for p in (pattern.fabric_name,) if p]
    if pattern.fabric_count:
        parts.insert(
            0, f"{pattern.fabric_count} count" + (" over two" if pattern.fabric_over_two else "")
        )
    return ", ".join(parts) or None


@router.get(
    "/patterns/{pattern_id}/export/pdf",
    summary="Chart PDF for Pattern Keeper or for printing",
    response_class=Response,
)
def export_pdf(
    pattern_id: str,
    session: SessionDep,
    principal: UserDep,
    kind: Literal["pattern_keeper", "print"] = "pattern_keeper",
    paper: Literal["letter", "a4"] = "letter",
    per_page: Annotated[int, Query(ge=20, le=99)] = 60,
) -> Response:
    chart, pattern = _chart(session, pattern_id)
    options = PdfOptions(
        kind=kind,
        paper=paper,
        per_page=per_page,
        fabric=_fabric(pattern),
        over_two=pattern.fabric_over_two,
        remembered=_remembered(session, principal.user_id),
        waste_percent=_waste(session, principal.user_id),
    )
    try:
        data = chart_pdf(chart, options)
    except ValueError as error:  # over 100 colours
        raise api_error(400, "too_many_colours_for_symbols", reason=str(error)) from error
    suffix = "Pattern Keeper" if kind == "pattern_keeper" else "print"
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(f"{chart.name} ({suffix}).pdf")},
    )


@router.get(
    "/patterns/{pattern_id}/export/png", summary="Chart as a picture", response_class=Response
)
def export_png(
    pattern_id: str, session: SessionDep, square: Annotated[int, Query(ge=1, le=32)] = 8
) -> Response:
    chart, _ = _chart(session, pattern_id)
    return Response(
        content=chart_png(chart, square),
        media_type="image/png",
        headers={"Content-Disposition": content_disposition(f"{chart.name}.png")},
    )


@router.get(
    "/patterns/{pattern_id}/export/csv", summary="Thread list (CSV)", response_class=Response
)
def export_csv(pattern_id: str, session: SessionDep, principal: UserDep) -> Response:
    chart, pattern = _chart(session, pattern_id)
    try:
        rows = thread_rows(
            chart,
            _remembered(session, principal.user_id),
            over_two=pattern.fabric_over_two,
            waste_percent=_waste(session, principal.user_id),
        )
    except ValueError as error:
        raise api_error(400, "too_many_colours_for_symbols", reason=str(error)) from error
    return Response(
        content=thread_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": content_disposition(f"{chart.name} threads.csv")},
    )

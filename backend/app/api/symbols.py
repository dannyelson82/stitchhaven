"""StitchHaven: chart symbols, "remember my symbols" and the test sheet (ADR 0012)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import audit
from app.auth.deps import UserDep
from app.db import get_session
from app.exports.test_sheet import test_sheet_pdf
from app.models_stitch import SymbolMemory
from app.symbol_memory import remembered
from app.symbols import SYMBOLS

router = APIRouter(prefix="/symbols", tags=["symbols"])
SessionDep = Annotated[Session, Depends(get_session)]


class SymbolOut(BaseModel):
    char: str
    family: str
    tier: int


class RememberedOut(BaseModel):
    thread: str
    symbol: str


@router.get("", response_model=list[SymbolOut], summary="The StitchHaven symbol set")
def list_symbols() -> list[SymbolOut]:
    return [SymbolOut(char=s.char, family=s.family, tier=s.tier) for s in SYMBOLS]


@router.get("/memory", response_model=list[RememberedOut], summary="Your remembered symbols")
def list_memory(session: SessionDep, principal: UserDep) -> list[RememberedOut]:
    return [
        RememberedOut(thread=thread, symbol=symbol)
        for thread, symbol in sorted(remembered(session, principal.user_id).items())
    ]


@router.delete("/memory", status_code=204, summary="Forget your remembered symbols")
def forget_memory(session: SessionDep, principal: UserDep) -> Response:
    session.execute(delete(SymbolMemory).where(SymbolMemory.owner_id == principal.user_id))
    audit.record(session, principal.actor, "symbols.forgotten", principal.user_id, {})
    session.commit()
    return Response(status_code=204)


@router.get("/test-sheet.pdf", summary="Printable symbol test sheet", response_class=Response)
def test_sheet(paper: Literal["letter", "a4"] = "letter") -> Response:
    return Response(
        content=test_sheet_pdf(paper),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="StitchHaven symbol test sheet.pdf"'},
    )

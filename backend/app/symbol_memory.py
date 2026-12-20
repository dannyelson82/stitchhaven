""" "Remember my symbols" (addendum §5, ADR 0012): the symbol each person likes per thread."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_stitch import SymbolMemory
from app.symbols import BY_CHAR


def remembered(session: Session, owner_id: str) -> dict[str, str]:
    """{"DMC 310": "■", ...} for this person."""
    rows = session.scalars(select(SymbolMemory).where(SymbolMemory.owner_id == owner_id))
    return {f"{row.brand} {row.code}": row.symbol for row in rows}


def remember(session: Session, owner_id: str, brand: str, code: str, symbol: str) -> None:
    """Saves one choice; only StitchHaven symbols are remembered."""
    if symbol not in BY_CHAR:
        return
    row = session.scalar(
        select(SymbolMemory).where(
            SymbolMemory.owner_id == owner_id,
            SymbolMemory.brand == brand,
            SymbolMemory.code == code,
        )
    )
    if row is None:
        session.add(SymbolMemory(owner_id=owner_id, brand=brand, code=code, symbol=symbol))
    else:
        row.symbol = symbol

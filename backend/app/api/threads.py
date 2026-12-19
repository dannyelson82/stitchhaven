"""StitchHaven: threads and colour (phase 0.5, ADR 0009, COLOUR.md).

- ``GET /api/threads``: the colour card (catalogue with calibrated colours).
- ``PUT/DELETE /api/threads/{brand}/{code}/calibration``: "match to my card".
- ``GET /api/threads/calibration.csv``: every correction as a readable file.
- ``GET /api/threads/convert``: brand converter (DMC ↔ Anchor) with ΔE2000.
- ``GET /api/stash``, ``PUT /api/stash/{brand}/{code}``: threads you own.
- ``GET /api/shopping``: what all your charts still need, minus the stash.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import audit
from app.auth.deps import UserDep
from app.codec import decode_uint16_layer, get_bit
from app.colour import delta_e_2000
from app.config import get_settings
from app.db import get_session
from app.http import api_error
from app.models import Pattern
from app.models_stitch import StashItem, ThreadCatalogue, UserSetting
from app.shopping import DEFAULT_WASTE_PERCENT, ProjectNeed, shopping_list, skeins_for
from app.threads import (
    canonical_brand,
    conversions,
    effective_hex,
    effective_lab,
    effective_p3,
    master_lab,
    seed_thread_catalogue,
    write_calibration_file,
)

router = APIRouter(tags=["threads"])


def _ensure_catalogue(session: Session) -> None:
    if not session.scalar(select(func.count()).select_from(ThreadCatalogue)):
        seed_thread_catalogue(session)


def _row(session: Session, brand: str, code: str) -> ThreadCatalogue:
    _ensure_catalogue(session)
    known = canonical_brand(brand)
    row = (
        session.execute(
            select(ThreadCatalogue).where(
                ThreadCatalogue.brand == known, func.lower(ThreadCatalogue.code) == code.lower()
            )
        ).scalar_one_or_none()
        if known
        else None
    )
    if row is None:
        raise api_error(404, "thread_not_found")
    return row


class ThreadOut(BaseModel):
    brand: str
    code: str
    name: str
    hex: str = Field(description="sRGB colour to show (calibrated when checked).")
    p3: str = Field(description='Display P3 "r g b" (0..1) of the same colour.')
    lab: tuple[float, float, float]
    original_hex: str
    original_lab: tuple[float, float, float]
    checked_at: datetime | None
    notes: str | None


def _out(row: ThreadCatalogue) -> ThreadOut:
    checked = row.checked_at
    return ThreadOut(
        brand=row.brand,
        code=row.code,
        name=row.name,
        hex=effective_hex(row),
        p3=effective_p3(row),
        lab=effective_lab(row),
        original_hex=row.srgb_hex,
        original_lab=master_lab(row),
        checked_at=checked.replace(tzinfo=UTC) if checked and checked.tzinfo is None else checked,
        notes=row.notes,
    )


@router.get("/threads", response_model=list[ThreadOut], summary="The colour card")
def list_threads(
    session: Annotated[Session, Depends(get_session)], brand: str = "DMC"
) -> list[ThreadOut]:
    _ensure_catalogue(session)
    known = canonical_brand(brand)
    if known is None:
        raise api_error(404, "thread_not_found")
    rows = session.execute(
        select(ThreadCatalogue).where(ThreadCatalogue.brand == known).order_by(ThreadCatalogue.id)
    ).scalars()
    return [_out(row) for row in rows]


class CalibrationIn(BaseModel):
    lab: tuple[
        Annotated[float, Field(ge=0, le=100)],
        Annotated[float, Field(ge=-128, le=128)],
        Annotated[float, Field(ge=-128, le=128)],
    ]
    notes: str | None = Field(None, max_length=500)


@router.put(
    "/threads/{brand}/{code}/calibration",
    response_model=ThreadOut,
    summary="Save how this thread really looks (from the calibration screen)",
)
def put_calibration(
    brand: str,
    code: str,
    body: CalibrationIn,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> ThreadOut:
    row = _row(session, brand, code)
    row.cal_l, row.cal_a, row.cal_b = body.lab
    row.checked_at = datetime.now(UTC)
    row.checked_by = principal.username[:64]
    row.notes = body.notes
    session.commit()
    write_calibration_file(
        session,
        get_settings().data_dir / "calibration",
        f"{row.brand} {row.code} checked by {row.checked_by}: Lab "
        + " ".join(f"{v:.2f}" for v in body.lab),
    )
    return _out(row)


@router.delete(
    "/threads/{brand}/{code}/calibration",
    response_model=ThreadOut,
    summary="Go back to the original colour",
)
def delete_calibration(
    brand: str,
    code: str,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> ThreadOut:
    row = _row(session, brand, code)
    row.cal_l = row.cal_a = row.cal_b = None
    row.checked_at = None
    row.checked_by = None
    audit.record(session, principal.actor, "thread.calibration_reset", f"{row.brand}:{row.code}")
    session.commit()
    write_calibration_file(
        session,
        get_settings().data_dir / "calibration",
        f"{row.brand} {row.code} reset to the original colour by {principal.username}",
    )
    return _out(row)


@router.get(
    "/threads/calibration.csv",
    response_class=PlainTextResponse,
    summary="Every calibration as a readable CSV file",
)
def calibration_csv(session: Annotated[Session, Depends(get_session)]) -> PlainTextResponse:
    path = write_calibration_file(
        session, get_settings().data_dir / "calibration", "calibration file downloaded"
    )
    return PlainTextResponse(
        path.read_text(encoding="utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="stitchhaven-calibration.csv"'},
    )


class ConversionOut(BaseModel):
    thread: ThreadOut
    confidence: str = Field(description="official, reconciled, single-source, or nearest.")
    delta_e: float = Field(description="CIEDE2000 between the two colours.")


@router.get(
    "/threads/convert",
    response_model=list[ConversionOut],
    summary="The matching thread in another brand",
)
def convert_thread(
    session: Annotated[Session, Depends(get_session)],
    brand: str,
    code: str,
    to: str = "Anchor",
) -> list[ConversionOut]:
    source = _row(session, brand, code)
    target = canonical_brand(to)
    if target is None or target == source.brand:
        raise api_error(400, "conversion_invalid")
    lab = effective_lab(source)
    out: list[ConversionOut] = []
    for conv in conversions().get((source.brand, source.code.lower()), ()):
        if conv.brand != target:
            continue
        try:
            row = _row(session, target, conv.code)
        except Exception:  # noqa: BLE001 - a table entry without a catalogue colour
            continue
        out.append(
            ConversionOut(
                thread=_out(row),
                confidence=conv.confidence,
                delta_e=round(delta_e_2000(lab, effective_lab(row)), 2),
            )
        )
    if not out:
        rows = session.execute(
            select(ThreadCatalogue).where(ThreadCatalogue.brand == target)
        ).scalars()
        best = min(rows, key=lambda row: delta_e_2000(lab, effective_lab(row)))
        out.append(
            ConversionOut(
                thread=_out(best),
                confidence="nearest",
                delta_e=round(delta_e_2000(lab, effective_lab(best)), 2),
            )
        )
    return out


# --- stash and shopping -------------------------------------------------------


class StashOut(BaseModel):
    brand: str
    code: str
    name: str
    hex: str
    skeins: float


class StashIn(BaseModel):
    skeins: float = Field(ge=0, le=999)


def _stash(session: Session, owner_id: str) -> list[StashItem]:
    return list(
        session.execute(
            select(StashItem).where(StashItem.owner_id == owner_id, StashItem.skeins > 0)
        ).scalars()
    )


@router.get("/stash", response_model=list[StashOut], summary="Threads you own")
def get_stash(
    session: Annotated[Session, Depends(get_session)], principal: UserDep
) -> list[StashOut]:
    out = []
    for item in _stash(session, principal.user_id):
        try:
            row = _row(session, item.brand, item.code)
            name, hex_colour = row.name, effective_hex(row)
        except Exception:  # noqa: BLE001 - a brand without a catalogue
            name, hex_colour = item.code, "#888888"
        out.append(
            StashOut(
                brand=item.brand, code=item.code, name=name, hex=hex_colour, skeins=item.skeins
            )
        )
    return sorted(out, key=lambda s: (s.brand, s.code.zfill(6)))


@router.put("/stash/{brand}/{code}", response_model=StashOut, summary="Set how many skeins you own")
def put_stash(
    brand: str,
    code: str,
    body: StashIn,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> StashOut:
    row = _row(session, brand, code)
    item = session.execute(
        select(StashItem).where(
            StashItem.owner_id == principal.user_id,
            StashItem.brand == row.brand,
            func.lower(StashItem.code) == row.code.lower(),
        )
    ).scalar_one_or_none()
    if item is None:
        item = StashItem(owner_id=principal.user_id, brand=row.brand, code=row.code, skeins=0)
        session.add(item)
    item.skeins = body.skeins
    session.commit()
    return StashOut(
        brand=row.brand, code=row.code, name=row.name, hex=effective_hex(row), skeins=item.skeins
    )


class ProjectNeedOut(BaseModel):
    pattern_id: str
    pattern_name: str
    skeins: float


class ShoppingLineOut(BaseModel):
    brand: str
    code: str
    name: str
    hex: str
    needed: float = Field(description="Skeins all your charts still need (unrounded).")
    owned: float
    to_buy: int
    projects: list[ProjectNeedOut]


class ShoppingOut(BaseModel):
    waste_percent: float
    lines: list[ShoppingLineOut]


def _remaining_stitches(pattern: Pattern) -> dict[int, float]:
    """Full-cross equivalents still to stitch, per palette index (1-based)."""
    grid, progress = pattern.grid, pattern.progress
    out: dict[int, float] = {}
    if grid is None:
        return out
    layers = [(grid.layer_full, progress.bitmap if progress else None, 1.0)]
    if grid.layer_half is not None:
        layers.append((grid.layer_half, progress.bitmap_half if progress else None, 0.5))
    if grid.layer_quarter is not None:
        layers.append((grid.layer_quarter, progress.bitmap_quarter if progress else None, 0.25))
    for layer, done, weight in layers:
        for index, colour in enumerate(decode_uint16_layer(layer)):
            if colour and (done is None or not get_bit(done, index)):
                out[colour] = out.get(colour, 0.0) + weight
    return out


def _waste_percent(session: Session, owner_id: str) -> float:
    row = session.execute(
        select(UserSetting).where(
            UserSetting.owner_id == owner_id, UserSetting.key == "waste_percent"
        )
    ).scalar_one_or_none()
    value = row.value if row is not None else DEFAULT_WASTE_PERCENT
    return float(value) if isinstance(value, (int, float)) else DEFAULT_WASTE_PERCENT


@router.get(
    "/shopping",
    response_model=ShoppingOut,
    summary="What your charts still need, minus your stash",
)
def get_shopping(
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
    patterns: Annotated[str | None, Query(description="Comma-separated chart ids")] = None,
) -> ShoppingOut:
    waste = _waste_percent(session, principal.user_id)
    query = select(Pattern).options(
        selectinload(Pattern.palette_entries),
        selectinload(Pattern.grid),
        selectinload(Pattern.progress),
    )
    if patterns:
        query = query.where(Pattern.id.in_([p for p in patterns.split(",") if p]))
    needs = []
    for pattern in session.execute(query).scalars():
        remaining = _remaining_stitches(pattern)
        for entry in pattern.palette_entries:
            stitches = remaining.get(entry.index_in_grid, 0.0)
            if stitches <= 0:
                continue
            skeins = skeins_for(
                stitches,
                fabric_count=pattern.fabric_count or 14,
                over_two=pattern.fabric_over_two,
                strands=entry.strands_full or 2,
                brand=entry.brand,
                waste_percent=waste,
            )
            needs.append(
                (
                    entry.brand,
                    entry.code,
                    entry.name,
                    entry.rgb_hex,
                    ProjectNeed(pattern.id, pattern.name, skeins),
                )
            )
    stash = {
        (item.brand, item.code.lower()): item.skeins for item in _stash(session, principal.user_id)
    }
    lines = shopping_list(needs, stash)
    return ShoppingOut(
        waste_percent=waste,
        lines=[
            ShoppingLineOut(
                brand=line.brand,
                code=line.code,
                name=line.name,
                hex=line.hex,
                needed=round(line.needed, 3),
                owned=line.owned,
                to_buy=line.to_buy,
                projects=[
                    ProjectNeedOut(
                        pattern_id=p.pattern_id,
                        pattern_name=p.pattern_name,
                        skeins=round(p.skeins, 3),
                    )
                    for p in line.projects
                ],
            )
            for line in lines
        ],
    )

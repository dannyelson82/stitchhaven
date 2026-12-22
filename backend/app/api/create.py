"""StitchHaven Create mode routes (phase 0.6, addendum §4, ADR 0010).

Wizard steps 1–3: Image → Size & fabric → Pick a version, then Start stitching.

- ``POST /api/create/designs``: upload a picture (kept in the data folder).
- ``GET /api/create/designs/{id}/image``: the picture, upright and in sRGB.
- ``GET /api/create/fabrics``; ``POST /api/create/designs/{id}/fabrics``: 3 suggestions.
- ``POST /api/create/designs/{id}/versions``: make versions (one per preset).
- ``POST …/versions/{vid}/fix-confetti``: a stronger clean-up of one version.
- ``POST …/versions/{vid}/start``: turn a version into a chart.
- ``DELETE /api/create/designs/{id}``: remove a design and its picture (audited).
"""

from __future__ import annotations

import base64
import io
import json
import shutil
import uuid
from dataclasses import asdict, replace
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Depends, Form, Query, UploadFile
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.ai import settings as ai_settings
from app.ai.provider import AiError
from app.ai.provider import provider as ai_provider
from app.ai.review import Facts as ReviewFacts
from app.ai.review import chart_png, picture_png
from app.ai.review import review as ai_review
from app.api.ai import ReviewOut, review_out
from app.api.ai import failure as ai_failure
from app.api.threads import _ensure_catalogue
from app.auth.deps import UserDep
from app.codec import decode_uint16_layer, encode_uint16_layer
from app.config import get_settings
from app.create.fabric_kinds import ALL_COUNTS, KINDS, allowed, kind
from app.create.fabrics import Fabric, fabric, fabrics, finished_size, suggest
from app.create.faces import detect_faces
from app.create.image import (
    Crop,
    ImageError,
    crop,
    fit,
    load_rgb,
    prepared_lab,
)
from app.create.lab import delta_e_2000
from app.create.pipeline import CatalogueThread, Conversion, PaletteColour, fix_confetti
from app.create.presets import PRESETS, stronger
from app.create.quality import report
from app.create.subject import subject_box, subject_map
from app.create.text import text_areas
from app.create.versions import Job, make_all
from app.db import get_session
from app.exports.common import choose_symbols
from app.formats.chart import ChartData, ChartError, Thread, persist_chart
from app.http import api_error
from app.models import Pattern
from app.models_stitch import Design, DesignVersion, ThreadCatalogue, UserSetting
from app.shopping import DEFAULT_WASTE_PERCENT
from app.symbol_memory import remembered
from app.threads import effective_lab

router = APIRouter(prefix="/create", tags=["create"])

PresetName = Literal["beginner", "classic", "detailed", "pixel"]
MIN_SIDE, MAX_SIDE = 20, 1000  # StitchHaven: was 500 (owner request)
MIN_COLOURS, MAX_COLOURS = 2, 100


class DesignOut(BaseModel):
    id: str
    name: str
    image_width: int
    image_height: int
    pattern_id: str | None


class CropIn(BaseModel):
    x: float = Field(0, ge=0, le=1)
    y: float = Field(0, ge=0, le=1)
    w: float = Field(1, gt=0, le=1)
    h: float = Field(1, gt=0, le=1)


class SizeIn(BaseModel):
    crop: CropIn = CropIn(x=0, y=0, w=1, h=1)
    width: int = Field(100, ge=MIN_SIDE, le=MAX_SIDE)
    height: int | None = Field(
        None,
        ge=MIN_SIDE,
        le=MAX_SIDE,
        description="StitchHaven: a chosen height; the picture is trimmed to fit. "
        "Left out: the picture's own shape.",
    )


class FabricOut(BaseModel):
    id: str
    name: str
    type: str
    hex: str


class SuggestionOut(BaseModel):
    fabric: FabricOut
    reason: str
    unstitched_percent: float
    low_contrast_percent: float


class SizeOut(BaseModel):
    width: int
    height: int
    suggestions: list[SuggestionOut]


class VersionsIn(SizeIn):
    fabric_id: str = "antique-white-aida"
    count: int = Field(14, description="Fabric count (stitches or threads per inch).")
    over_two: bool = False
    fabric_kind: str | None = Field(
        None, description="StitchHaven: Aida, evenweave, linen, ... (see /create/fabric-kinds)."
    )
    remove_background: bool = False
    max_colours: int | None = Field(
        None,
        ge=MIN_COLOURS,
        le=MAX_COLOURS,
        description="StitchHaven: at most this many colours in every version. "
        "Left out: each version's own number.",
    )
    outlines: bool = Field(
        False, description="StitchHaven (ADR 0025): backstitch the picture's ink outlines."
    )
    presets: list[PresetName] = ["beginner", "classic", "detailed"]


class PaletteOut(BaseModel):
    code: str
    name: str
    hex: str
    count: int
    low_contrast: bool = Field(description="Under ΔE 10 from the fabric: hard to see.")


class VersionOut(BaseModel):
    id: str
    preset: str
    width: int
    height: int
    grid: str = Field(description="uint16 little-endian palette indices, base64 (0 = fabric).")
    palette: list[PaletteOut]
    report: dict[str, object]
    finished_inches: tuple[float, float]
    backstitch: list[tuple[int, int, int, int]] = Field(
        default_factory=list, description="Outlines x1, y1, x2, y2 between grid corners."
    )
    backstitch_colour: int = Field(0, description="1-based palette index of the outlines.")
    faces: int = Field(0, description="Faces found (their eyes are kept).")
    small_faces: int = Field(0, description="Faces too small in stitches for clear eyes.")
    text_lines: int = Field(0, description="StitchHaven: lines of lettering kept readable.")
    text_readable_width: int | None = Field(
        None, description="A width that would make the smallest lettering easy to read."
    )


class StartIn(BaseModel):
    name: str | None = Field(None, max_length=200)


class StartOut(BaseModel):
    pattern_id: str


def _design(session: Session, design_id: str) -> Design:
    design = session.get(Design, design_id)
    if design is None:
        raise api_error(404, "design_not_found")
    return design


def _image_path(design: Design) -> str:
    if not design.image_path:
        raise api_error(404, "design_not_found")
    return str(get_settings().data_dir / design.image_path)


def _picture(design: Design) -> Image.Image:
    with open(_image_path(design), "rb") as fh:
        return load_rgb(fh.read())


def _fabric_out(f: Fabric) -> FabricOut:
    return FabricOut(id=f.id, name=f.name, type=f.type, hex=f.hex)


@router.post("/designs", response_model=DesignOut, summary="Start a design from a picture")
async def create_design(
    file: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
    name: Annotated[str | None, Form(max_length=200)] = None,
) -> DesignOut:
    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
    try:
        image = load_rgb(data)
    except ImageError as exc:
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc
    design_id = uuid.uuid4().hex
    folder = settings.data_dir / "designs" / design_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "original").write_bytes(data)
    title = (name or (file.filename or "Design").rsplit(".", 1)[0]).strip()[:200] or "Design"
    design = Design(
        id=design_id,
        owner_id=principal.user_id,
        name=title,
        image_path=f"designs/{design_id}/original",
        width=100,
        height=max(1, round(100 * image.size[1] / image.size[0])),
        preset="classic",
        settings_json=json.dumps({"image_size": list(image.size)}),
    )
    session.add(design)
    session.commit()
    return DesignOut(
        id=design.id,
        name=design.name,
        image_width=image.size[0],
        image_height=image.size[1],
        pattern_id=None,
    )


@router.get("/designs", response_model=list[DesignOut], summary="Your designs, newest first")
def list_designs(
    session: Annotated[Session, Depends(get_session)], principal: UserDep
) -> list[DesignOut]:
    rows = session.execute(
        select(Design)
        .where(Design.owner_id == principal.user_id)
        .order_by(Design.created_at.desc())
    ).scalars()
    out = []
    for row in rows:
        size = json.loads(row.settings_json or "{}").get("image_size", [0, 0])
        out.append(
            DesignOut(
                id=row.id,
                name=row.name,
                image_width=size[0],
                image_height=size[1],
                pattern_id=row.pattern_id,
            )
        )
    return out


@router.get("/designs/{design_id}/image", summary="The picture (upright, sRGB JPEG)")
def design_image(
    design_id: str,
    session: Annotated[Session, Depends(get_session)],
    max: Annotated[int, Query(ge=64, le=2048)] = 1024,  # noqa: A002
) -> Response:
    image = _picture(_design(session, design_id))
    image.thumbnail((max, max))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=88)
    return Response(out.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.delete("/designs/{design_id}", status_code=204, summary="Delete a design and its picture")
def delete_design(
    design_id: str, session: Annotated[Session, Depends(get_session)], principal: UserDep
) -> Response:
    design = _design(session, design_id)
    folder = get_settings().data_dir / "designs" / design.id
    audit.record(session, principal.actor, "design.deleted", design.id, {"name": design.name})
    session.delete(design)
    session.commit()
    shutil.rmtree(folder, ignore_errors=True)
    return Response(status_code=204)


class FabricKindOut(BaseModel):
    id: str
    name: str
    counts: list[int]
    over_two: str = Field(description="never, optional or usual.")
    default_count: int


@router.get(
    "/fabric-kinds",
    response_model=list[FabricKindOut],
    summary="StitchHaven: every kind of fabric with its counts",
)
def list_fabric_kinds() -> list[FabricKindOut]:
    return [
        FabricKindOut(
            id=k.id,
            name=k.name,
            counts=list(k.counts),
            over_two=k.over_two,
            default_count=k.default_count,
        )
        for k in KINDS
    ]
class SubjectOut(BaseModel):
    found: bool
    crop: CropIn | None = Field(None, description="The subject with a margin, as shares.")


@router.get(
    "/designs/{design_id}/subject",
    response_model=SubjectOut,
    summary="Where the picture's main subject is, for \"Crop to the subject\" (ADR 0027)",
)
def find_subject(design_id: str, session: Annotated[Session, Depends(get_session)]) -> SubjectOut:
    box = subject_box(_picture(_design(session, design_id)))
    if box is None:
        return SubjectOut(found=False, crop=None)
    return SubjectOut(found=True, crop=CropIn(x=box[0], y=box[1], w=box[2], h=box[3]))


@router.get("/fabrics", response_model=list[FabricOut], summary="Every fabric colour")
def list_fabrics() -> list[FabricOut]:
    return [_fabric_out(f) for f in fabrics()]


def _sized(design: Design, body: SizeIn) -> tuple[Image.Image, int, int]:
    """The cropped picture and the chart's width and height. StitchHaven: the picture is
    never stretched. With a chosen height it's trimmed to the chosen shape. Keeping its
    shape, a picture taller than :data:`MAX_SIDE` stitches gets a smaller width instead
    of being squashed (900 across a 3 × 4 poster: 750 × 1000, not 900 × 1000)."""
    image = crop(_picture(design), Crop(body.crop.x, body.crop.y, body.crop.w, body.crop.h))
    if body.height is not None:
        return fit(image, body.width, body.height), body.width, body.height
    w, h = image.size
    height = round(body.width * h / w)
    if height > MAX_SIDE:
        return image, max(MIN_SIDE, round(MAX_SIDE * w / h)), MAX_SIDE
    if height < MIN_SIDE:  # a very wide picture: trimmed rather than stretched
        return fit(image, body.width, MIN_SIDE), body.width, MIN_SIDE
    return image, body.width, height


def _small_lab(
    design: Design, body: SizeIn, preset_name: str = "classic"
) -> tuple[np.ndarray[tuple[int, ...], np.dtype[np.float64]], int, int]:
    p = PRESETS[preset_name]
    image, width, height = _sized(design, body)
    lab = prepared_lab(
        image,
        width,
        height,
        smooth=p.smooth,
        contrast=p.contrast,
        saturation=p.saturation,
        pixel_art=p.pixel_art,
    )
    return lab, width, height


@router.post(
    "/designs/{design_id}/fabrics",
    response_model=SizeOut,
    summary="Stitch size for a width, and 3 fabric suggestions",
)
def suggest_fabrics(
    design_id: str, body: SizeIn, session: Annotated[Session, Depends(get_session)]
) -> SizeOut:
    design = _design(session, design_id)
    try:
        lab, width, height = _small_lab(design, body)
    except ImageError as exc:
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc
    return SizeOut(
        width=width,
        height=height,
        suggestions=[
            SuggestionOut(
                fabric=_fabric_out(s.fabric),
                reason=s.reason,
                unstitched_percent=s.unstitched_percent,
                low_contrast_percent=s.low_contrast_percent,
            )
            for s in suggest(lab)
        ],
    )


def _catalogue(session: Session) -> list[CatalogueThread]:
    _ensure_catalogue(session)
    rows = session.execute(select(ThreadCatalogue).where(ThreadCatalogue.brand == "DMC")).scalars()
    return [CatalogueThread(r.code, r.name, effective_lab(r)) for r in rows]


def _waste(session: Session, owner_id: str) -> float:
    row = session.execute(
        select(UserSetting).where(
            UserSetting.owner_id == owner_id, UserSetting.key == "waste_percent"
        )
    ).scalar_one_or_none()
    return (
        float(row.value)
        if row is not None and isinstance(row.value, (int, float))
        else DEFAULT_WASTE_PERCENT
    )


def _save_version(
    session: Session, design: Design, preset: str, result: Conversion, settings: dict[str, object]
) -> DesignVersion:
    latest = session.execute(
        select(DesignVersion.version)
        .where(DesignVersion.design_id == design.id)
        .order_by(DesignVersion.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    h, w = result.grid.shape
    row = DesignVersion(
        id=uuid.uuid4().hex,
        design_id=design.id,
        version=(latest or 0) + 1,
        layer_full=encode_uint16_layer(result.grid.ravel().tolist()),
        layers_json=json.dumps(
            {
                "width": w,
                "height": h,
                "protect": base64.b64encode(np.packbits(result.protect.ravel()).tobytes()).decode(),
                "settings": settings,
                # StitchHaven (ADR 0025)
                "backstitch": result.backstitch,
                "backstitch_colour": result.backstitch_colour,
                "faces": result.faces,
                "small_faces": result.small_faces,
                # StitchHaven (ADR 0029)
                "text_lines": result.text_lines,
                "text_readable_width": result.text_readable_width,
            }
        ),
        palette_json=json.dumps([asdict(c) for c in result.palette]),
        note=preset,
    )
    session.add(row)
    session.flush()
    return row


def _load_version(row: DesignVersion) -> tuple[Conversion, dict[str, object]]:
    layers = json.loads(row.layers_json)
    w, h = int(layers["width"]), int(layers["height"])
    grid = np.array(decode_uint16_layer(row.layer_full), dtype=np.int32).reshape(h, w)
    protect = np.unpackbits(np.frombuffer(base64.b64decode(layers["protect"]), dtype=np.uint8))
    palette = [
        PaletteColour(
            c["code"], c["name"], (c["lab"][0], c["lab"][1], c["lab"][2]), c["hex"], c["count"]
        )
        for c in json.loads(row.palette_json)
    ]
    conversion = Conversion(
        grid=grid,
        palette=palette,
        protect=protect[: w * h].reshape(h, w).astype(bool),
        backstitch=[
            (int(a), int(b), int(c), int(d)) for a, b, c, d in layers.get("backstitch", [])
        ],
        backstitch_colour=int(layers.get("backstitch_colour", 0)),
        faces=int(layers.get("faces", 0)),
        small_faces=int(layers.get("small_faces", 0)),
        text_lines=int(layers.get("text_lines", 0)),
        text_readable_width=layers.get("text_readable_width"),
    )
    return conversion, dict(layers.get("settings", {}))


def _version_out(
    row: DesignVersion, conversion: Conversion, settings: dict[str, object], waste: float
) -> VersionOut:
    h, w = conversion.grid.shape
    count = int(settings.get("count", 14))  # type: ignore[call-overload]
    over_two = bool(settings.get("over_two", False))
    chosen = fabric(str(settings.get("fabric_id", ""))) or fabrics()[1]
    return VersionOut(
        id=row.id,
        preset=row.note or "classic",
        width=w,
        height=h,
        grid=base64.b64encode(encode_uint16_layer(conversion.grid.ravel().tolist())).decode(),
        palette=[
            PaletteOut(
                code=c.code,
                name=c.name,
                hex=c.hex,
                count=c.count,
                low_contrast=bool(delta_e_2000(np.array(c.lab), np.array(chosen.lab)) < 10),
            )
            for c in conversion.palette
        ],
        report=report(
            conversion.grid,
            fabric_count=count,
            over_two=over_two,
            waste_percent=waste,
            kept=conversion.protect,  # StitchHaven (ADR 0025)
        ).as_dict(),
        finished_inches=finished_size(w, h, count, over_two),
        backstitch=conversion.backstitch,
        backstitch_colour=conversion.backstitch_colour,
        faces=conversion.faces,
        small_faces=conversion.small_faces,
        text_lines=conversion.text_lines,
        text_readable_width=conversion.text_readable_width,
    )


@router.post(
    "/designs/{design_id}/versions",
    response_model=list[VersionOut],
    summary="Make one version per preset, each with its quality report",
)
def make_versions(
    design_id: str,
    body: VersionsIn,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> list[VersionOut]:
    design = _design(session, design_id)
    chosen = fabric(body.fabric_id)
    if chosen is None:
        raise api_error(400, "fabric_unknown")
    # StitchHaven: every count sold for the chosen kind of fabric.
    if body.fabric_kind is not None:
        if kind(body.fabric_kind) is None:
            raise api_error(400, "fabric_unknown")
        if not allowed(body.fabric_kind, body.count, body.over_two):
            raise api_error(400, "fabric_count_invalid")
    elif body.count not in ALL_COUNTS:
        raise api_error(400, "fabric_count_invalid")
    catalogue = _catalogue(session)
    waste = _waste(session, principal.user_id)
    settings: dict[str, object] = {
        "crop": body.crop.model_dump(),
        "width": body.width,
        "height": body.height,
        "max_colours": body.max_colours,
        "fabric_id": chosen.id,
        "count": body.count,
        "over_two": body.over_two,
        "fabric_kind": body.fabric_kind,
        "remove_background": body.remove_background,
        "outlines": body.outlines,
    }
    out = []
    try:
        image, width, height = _sized(design, body)
    except ImageError as exc:
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc
    settings["width"] = width
    # StitchHaven (ADR 0025): faces get their eyes and skin shades kept.
    faces = detect_faces(image, width, height)
    # StitchHaven (ADR 0029): lettering is found in the full-size picture and kept.
    text = text_areas(image, width, height)
    # StitchHaven (ADR 0027): the main subject counts more, and finds the background.
    subject = subject_map(image, width, height)
    # StitchHaven: the versions are made side by side (app/create/versions.py).
    names = list(dict.fromkeys(body.presets))
    jobs = []
    for name in names:
        p = PRESETS[name]
        if body.max_colours is not None and not p.pixel_art:
            p = replace(p, max_colours=body.max_colours)  # StitchHaven: chosen colours
        jobs.append(
            Job(
                image=image,
                width=width,
                height=height,
                preset=p,
                catalogue=catalogue,
                fabric_lab=chosen.lab,
                remove_background=body.remove_background,
                outlines=body.outlines,
                faces=faces,
                subject=subject,
                text=text,
            )
        )
    for name, result in zip(names, make_all(jobs), strict=True):
        row = _save_version(session, design, name, result, settings)
        out.append(_version_out(row, result, settings, waste))
    design.width, design.height = width, height
    design.crop_json = json.dumps(settings["crop"])
    design.fabric_json = json.dumps(
        {"id": chosen.id, "count": body.count, "over_two": body.over_two}
    )
    design.settings_json = json.dumps({**json.loads(design.settings_json or "{}"), **settings})
    session.commit()
    return out


def _version(session: Session, design: Design, version_id: str) -> DesignVersion:
    row = session.get(DesignVersion, version_id)
    if row is None or row.design_id != design.id:
        raise api_error(404, "design_not_found")
    return row


@router.post(
    "/designs/{design_id}/versions/{version_id}/fix-confetti",
    response_model=VersionOut,
    summary="Fix confetti: merge lone stitches into the colour around them",
)
def fix_version(
    design_id: str,
    version_id: str,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> VersionOut:
    design = _design(session, design_id)
    conversion, settings = _load_version(_version(session, design, version_id))
    row = _version(session, design, version_id)
    preset = PRESETS.get(row.note or "classic", PRESETS["classic"])
    fixed = fix_confetti(conversion, stronger(preset))
    new = _save_version(session, design, row.note or "classic", fixed, settings)
    session.commit()
    return _version_out(new, fixed, settings, _waste(session, principal.user_id))


class ReviewIn(BaseModel):
    language: Literal["en", "fr"] = "en"


@router.post(
    "/designs/{design_id}/versions/{version_id}/review",
    response_model=ReviewOut,
    summary="Review my preview: AI suggestions only, never changes the chart (ADR 0026)",
)
def review_version(
    design_id: str,
    version_id: str,
    body: ReviewIn,
    session: Annotated[Session, Depends(get_session)],
) -> ReviewOut:
    design = _design(session, design_id)
    conversion, settings = _load_version(_version(session, design, version_id))
    config = ai_settings.load(session)
    try:
        ai = ai_provider(config)
    except AiError as error:
        raise ai_failure(error) from error
    raw_crop = settings.get("crop")
    size = SizeIn(
        crop=CropIn(**raw_crop) if isinstance(raw_crop, dict) else CropIn(x=0, y=0, w=1, h=1),
        width=int(conversion.grid.shape[1]),
        height=settings.get("height") if isinstance(settings.get("height"), int) else None,  # type: ignore[arg-type]
    )
    try:
        image, _, _ = _sized(design, size)
    except ImageError as exc:
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc
    h, w = conversion.grid.shape
    count = int(settings.get("count", 14))  # type: ignore[call-overload]
    over_two = bool(settings.get("over_two", False))
    chosen = fabric(str(settings.get("fabric_id", ""))) or fabrics()[1]
    inches = finished_size(w, h, count, over_two)
    outline_hex = (
        conversion.palette[conversion.backstitch_colour - 1].hex
        if conversion.backstitch_colour
        else None
    )
    facts = ReviewFacts(
        width=w,
        height=h,
        colours=len(conversion.palette),
        fabric=f"{chosen.name} {chosen.type}",
        count=f"{count} over 2" if over_two else str(count),
        inches=f"{inches[0]} × {inches[1]} in",
        faces=conversion.faces,
        outlines=len(conversion.backstitch),
    )
    chart = chart_png(
        conversion.grid,
        [c.hex for c in conversion.palette],
        chosen.hex,
        conversion.backstitch,
        outline_hex,
    )
    try:
        result = ai_review(ai, config, picture_png(image), chart, facts, body.language)
    except AiError as error:
        raise ai_failure(error) from error
    return review_out(result)


@router.post(
    "/designs/{design_id}/versions/{version_id}/start",
    response_model=StartOut,
    summary="Start stitching: turn this version into a chart",
)
def start_version(
    design_id: str,
    version_id: str,
    body: StartIn,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> StartOut:
    design = _design(session, design_id)
    conversion, settings = _load_version(_version(session, design, version_id))
    h, w = conversion.grid.shape
    chosen = fabric(str(settings.get("fabric_id", ""))) or fabrics()[1]
    chart = ChartData(
        width=w,
        height=h,
        name=(body.name or design.name)[:200],
        palette=[Thread(code=c.code, name=c.name, rgb_hex=c.hex) for c in conversion.palette],
        full=conversion.grid.ravel().tolist(),
        fabric_count=int(settings.get("count", 14)),  # type: ignore[call-overload]
        # StitchHaven (ADR 0025): the outlines, if any.
        backstitch=[
            {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "palette_index": conversion.backstitch_colour}
            for x1, y1, x2, y2 in conversion.backstitch
        ]
        if conversion.backstitch_colour
        else [],
    )
    # StitchHaven (phase 0.7): StitchHaven symbols, honouring "remember my symbols".
    for thread, symbol in zip(
        chart.palette, choose_symbols(chart, remembered(session, principal.user_id)), strict=True
    ):
        thread.symbol = symbol
    try:
        pattern_id = persist_chart(session, chart, source_filename=f"{design.name} (Create)")
    except ChartError as exc:
        raise api_error(400, "chart_file_invalid", message=str(exc)) from exc
    pattern = session.get(Pattern, pattern_id)
    if pattern is not None:
        pattern.fabric_type = str(settings.get("fabric_kind") or chosen.type)
        pattern.fabric_name = chosen.name
        pattern.fabric_over_two = bool(settings.get("over_two", False))
        pattern.fabric_lab_l, pattern.fabric_lab_a, pattern.fabric_lab_b = chosen.lab
    design.pattern_id = pattern_id
    session.commit()
    return StartOut(pattern_id=pattern_id)

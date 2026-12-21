"""StitchHaven: read a photo chart's key from another photo (ADR 0022).

``POST /api/imports/{job_id}/key`` takes one or more photos of the chart's key, for a
chart imported from a photo or scan (engine D) whose key wasn't in the same picture.
The chart is read again with those photos as its key, and each symbol that still has
no thread number gets the one the key gives it. Numbers the user typed are kept.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.imports import (
    _ALLOWED_TYPES,
    _get_job,
    _job_dir,
    _require_editable,
    _result_of,
    _save_result,
    _source_path,
)
from app.config import get_settings
from app.db import get_session
from app.engine_d import detect_engine_d
from app.http import api_error

router = APIRouter(prefix="/imports", tags=["import"])

MAX_KEY_PHOTOS = 6


class PhotoKeyOut(BaseModel):
    photos: int
    filled: int
    """Symbols that got a thread number from the key."""
    still_empty: int
    """Symbols still without one."""


@router.post(
    "/{job_id}/key",
    response_model=PhotoKeyOut,
    summary="Read the chart's key from other photos and fill in the thread numbers",
)
async def add_key_photos(
    job_id: str,
    photos: list[UploadFile],
    session: Annotated[Session, Depends(get_session)],
) -> PhotoKeyOut:
    job = _get_job(session, job_id)
    _require_editable(job)
    result = _result_of(job)
    if (result.get("detection") or {}).get("grid_type") != "D":
        raise api_error(400, "import_key_needs_photo_chart")
    palette = result["config"].get("palette") or []
    if not palette:
        raise api_error(400, "import_config_incomplete")

    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    job_dir = _job_dir(settings, job.id)
    saved: list[Path] = []
    for number, photo in enumerate(photos[:MAX_KEY_PHOTOS], start=1):
        ext, kind = _ALLOWED_TYPES.get(photo.content_type or "", ("", ""))
        if kind != "image":
            raise api_error(400, "import_unsupported_file_type")
        data = await photo.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
        path = job_dir / f"key-{number}.{ext}"
        path.write_bytes(data)
        saved.append(path)
    if not saved:
        raise api_error(400, "import_key_no_photos")

    source = _source_path(settings, job, result)
    kind = "pdf" if result.get("source_ext") == "pdf" else "image"
    read = await run_in_threadpool(detect_engine_d, source, kind, saved)

    # Symbols are matched by their key: the user may have added or removed rows.
    found = {
        entry.symbol_key: entry
        for entry in (read.palette if read is not None else [])
        if entry.code
    }
    filled = 0
    for entry in palette:
        thread = found.get(entry.get("symbol_key"))
        if not entry.get("code") and thread is not None:
            entry.update(code=thread.code, name=thread.name, rgb_hex=thread.rgb_hex)
            filled += 1
    _save_result(job, result)
    session.commit()
    return PhotoKeyOut(
        photos=len(saved),
        filled=filled,
        still_empty=sum(1 for entry in palette if not entry.get("code")),
    )

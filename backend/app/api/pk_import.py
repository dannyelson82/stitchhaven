"""StitchHaven: a chart and its Pattern Keeper progress in one import (ADR 0018).

``POST /api/imports/{job_id}/pattern-keeper`` takes Pattern Keeper's progress file for
the chart being imported, and screenshots of Pattern Keeper's thread list. It:

1. checks the progress file has one square per square of the chart;
2. reads the thread list (number and stitches left per row) from the screenshots;
3. compares it with the chart and its progress, and applies Pattern Keeper's thread
   swaps to the import's palette (each swapped thread remembers the chart's number);
4. keeps the done squares, so saving the import creates the chart with them marked
   (one progress change labelled ``import:pattern-keeper``, not today's stitching).

Nothing is saved as a chart until the user saves the import. Swaps stay editable in the
palette step like any thread.
"""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter, Depends, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.imports import _get_job, _painted_layers, _require_editable, _result_of, _save_result
from app.codec import bitmap_from_indices, bytes_to_base64
from app.config import get_settings
from app.db import get_session
from app.dmc_codes import find
from app.http import api_error
from app.progress_import.pattern_keeper import PatternKeeperError, read_pk_progress
from app.progress_import.pk_threads import (
    AppRow,
    match_threads,
    merge_rows,
    read_words,
    thread_rows,
)
from app.threads import shipped

router = APIRouter(prefix="/imports", tags=["import"])

SOURCE = "import:pattern-keeper"
MAX_SCREENSHOTS = 20


class ThreadMatchOut(BaseModel):
    index: int
    chart_code: str
    app_code: str | None
    status: Literal["same", "swap", "check", "missing"]
    name: str | None
    """Name of the thread now used (the swap's, when there is one)."""


class PatternKeeperOut(BaseModel):
    done: int
    unmarked: int
    first_stitched: str | None
    last_stitched: str | None
    other_parts: bool
    screenshots: int
    rows_read: int
    threads: list[ThreadMatchOut]


def _dmc() -> dict[str, Any]:
    return {thread.code.upper(): thread for thread in shipped("DMC")}


def _read_shots(images: list[bytes], known: frozenset[str]) -> list[AppRow]:
    return merge_rows([thread_rows(read_words(image), known) for image in images])


@router.post(
    "/{job_id}/pattern-keeper",
    response_model=PatternKeeperOut,
    summary="Add Pattern Keeper's progress and thread swaps to this import",
)
async def add_pattern_keeper(
    job_id: str,
    progress: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    screenshots: list[UploadFile] | None = None,
) -> PatternKeeperOut:
    job = _get_job(session, job_id)
    _require_editable(job)
    result = _result_of(job)
    config = result["config"]
    columns, rows = config.get("columns"), config.get("rows")
    palette = config.get("palette") or []
    if not columns or not rows or not palette:
        raise api_error(400, "import_config_incomplete")

    settings = get_settings()
    max_bytes = settings.import_max_upload_mb * 1024 * 1024
    data = await progress.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
    try:
        pk = read_pk_progress(data)
    except PatternKeeperError as exc:
        raise api_error(400, "progress_import_file_unreadable", message=str(exc)) from exc
    squares = columns * rows
    if pk.done.size != squares:
        raise api_error(
            400,
            "progress_import_file_size_mismatch",
            file_squares=int(pk.done.size),
            chart_squares=squares,
        )

    images: list[bytes] = []
    for shot in (screenshots or [])[:MAX_SCREENSHOTS]:
        image = await shot.read(max_bytes + 1)
        if len(image) > max_bytes:
            raise api_error(400, "import_file_too_large", max_mb=settings.import_max_upload_mb)
        images.append(image)

    cells = np.array(_painted_layers(config, columns, rows).full, dtype=np.int64)
    done = pk.done & (cells > 0)
    done_by_thread = Counter(int(v) for v in cells[done])
    totals = Counter(int(v) for v in cells[cells > 0])

    # Start again from the chart's own numbers, so sending new screenshots replaces
    # earlier swaps rather than stacking on them.
    for entry in palette:
        original = entry.pop("replaces", None)
        if original:
            entry.update(code=original["code"], name=original["name"], rgb_hex=original["rgb_hex"])
    chart = [
        (str(entry["code"]), totals[i] - done_by_thread[i])
        for i, entry in enumerate(palette, start=1)
    ]
    dmc = _dmc()
    try:
        # StitchHaven (ADR 0037): specialty codes only when the chart uses them, so a
        # symbol misread as "C" never turns 310 into C310.
        specialty = {code.upper() for code, _ in chart if code.upper() not in dmc and find(code)}
        known = frozenset(dmc) | frozenset(specialty)
        app_rows = await run_in_threadpool(_read_shots, images, known) if images else []
    except Exception as exc:  # pragma: no cover - a broken picture
        raise api_error(400, "create_image_invalid", message=str(exc)) from exc
    matches = match_threads(chart, app_rows) if app_rows else []

    threads_out: list[ThreadMatchOut] = []
    for match in matches:
        entry = palette[match.index - 1]
        if match.status in ("swap", "check") and match.app_code is not None:
            thread = dmc.get(match.app_code)
            entry["replaces"] = {
                "code": entry["code"],
                "name": entry["name"],
                "rgb_hex": entry["rgb_hex"],
                "status": match.status,
            }
            entry["code"] = thread.code if thread is not None else match.app_code
            if thread is not None:
                entry["name"] = thread.name
                entry["rgb_hex"] = thread.hex
        threads_out.append(
            ThreadMatchOut(
                index=match.index,
                chart_code=match.chart_code,
                app_code=match.app_code,
                status=match.status,
                name=entry.get("name"),
            )
        )

    indices = [int(i) for i in np.nonzero(done)[0]]
    result["pattern_keeper"] = {
        "squares": squares,
        "done": bytes_to_base64(bitmap_from_indices(indices, squares)),
        "count": len(indices),
    }
    config["palette"] = palette
    result["config"] = config
    _save_result(job, result)
    session.commit()
    return PatternKeeperOut(
        done=len(indices),
        unmarked=pk.unmarked,
        first_stitched=pk.first_stitched.date().isoformat() if pk.first_stitched else None,
        last_stitched=pk.last_stitched.date().isoformat() if pk.last_stitched else None,
        other_parts=pk.has_other_parts,
        screenshots=len(images),
        rows_read=len(app_rows),
        threads=threads_out,
    )

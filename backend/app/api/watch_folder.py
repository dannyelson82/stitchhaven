"""StitchHaven: the watch folder on the Import screen (ADR 0033)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, watch_folder
from app.auth.deps import UserDep, require_admin
from app.config import Settings, get_settings
from app.db import get_session
from app.http import api_error
from app.models import ImportJob
from app.models_watch import WatchedFile

router = APIRouter(prefix="/watch-folder", tags=["watch folder"])
SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


class WaitingOut(BaseModel):
    job_id: str
    file: str
    """Where it is in the watch folder (folders included)."""
    found_at: datetime
    reading: bool
    """Still being read (detection running)."""


class WatchFolderOut(BaseModel):
    available: bool
    """A watch folder is set up (the /charts folder exists)."""
    interval_minutes: float
    last_look: datetime | None
    looking: bool
    waiting: list[WaitingOut]


class LookOut(BaseModel):
    found: int


@router.get("", response_model=WatchFolderOut, summary="Watch folder state and charts waiting")
def state(session: SessionDep, settings: SettingsDep, _user: UserDep) -> WatchFolderOut:
    rows = {
        row.job_id: row
        for row in session.scalars(select(WatchedFile).where(WatchedFile.job_id.is_not(None)))
    }
    jobs = session.scalars(
        select(ImportJob)
        .where(ImportJob.id.in_(list(rows)), ImportJob.status != "committed")
        .order_by(ImportJob.created_at.desc())
    ).all()  # only the signed-in person's own jobs (app/ownership.py)
    waiting = []
    for job in jobs:
        row = rows[job.id]
        waiting.append(
            WaitingOut(
                job_id=job.id,
                file=row.path,
                found_at=row.seen_at,
                reading=bool(json.loads(job.result_json).get("detecting", False)),
            )
        )
    return WatchFolderOut(
        available=watch_folder.folder(settings) is not None,
        interval_minutes=settings.watch_interval_minutes,
        last_look=watch_folder.STATUS.last_look,
        looking=watch_folder.STATUS.running,
        waiting=waiting,
    )


@router.post(
    "/look",
    response_model=LookOut,
    summary="Look in the watch folder now (admins)",
    dependencies=[Depends(require_admin)],
)
def look_now(
    session: SessionDep, settings: SettingsDep, background_tasks: BackgroundTasks
) -> LookOut:
    if watch_folder.folder(settings) is None:
        raise api_error(400, "watch_folder_missing")
    made = watch_folder.collect(session, settings)
    background_tasks.add_task(watch_folder.detect, made)
    return LookOut(found=len(made))


@router.post("/{job_id}/remove", status_code=204, summary="Take a chart off the waiting list")
def remove(job_id: str, session: SessionDep, settings: SettingsDep, user: UserDep) -> None:
    """The file stays in the folder and isn't imported again."""
    job = session.get(ImportJob, job_id)
    row = session.scalars(select(WatchedFile).where(WatchedFile.job_id == job_id)).first()
    if job is None or row is None or job.status == "committed":
        raise api_error(404, "import_not_found")
    if job.owner_id is not None and job.owner_id != user.user_id and not user.is_admin:
        raise api_error(404, "import_not_found")
    row.job_id, row.note = None, "removed"
    session.delete(job)
    audit.record(session, user.actor, "watch_folder.removed", job_id, {"file": row.path})
    session.commit()
    shutil.rmtree(settings.imports_dir / job_id, ignore_errors=True)

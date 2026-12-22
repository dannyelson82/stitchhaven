"""StitchHaven: the watch folder (ADR 0033, SPEC §3 "/charts").

Chart PDFs and pictures dropped into a folder (read-only in the container) become
import jobs, read by the same detection as an upload, and wait on the Import screen to
be checked. Each file is imported once: a renamed, moved or re-copied file is known by
its SHA-256. Files are never changed or deleted.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.imports_engine import pdf_page_count, sha256_file
from app.models_auth import User
from app.models_watch import WatchedFile

logger = logging.getLogger(__name__)

KINDS: dict[str, tuple[str, str]] = {
    ".pdf": ("pdf", "pdf"),
    ".png": ("png", "image"),
    ".jpg": ("jpg", "image"),
    ".jpeg": ("jpg", "image"),
}
"""File ending → (ending on disk, job kind), as for uploads."""
SETTLE_SECONDS = 60.0
"""A file changed more recently than this may still be copying: it waits for the next look."""


@dataclass
class Status:
    last_look: datetime | None = None
    last_found: int = 0
    last_error: str | None = None
    running: bool = False


STATUS = Status()


def folder(settings: Settings) -> Path | None:
    """The watch folder, if it's there."""
    path = settings.watch_dir
    return path if path is not None and path.is_dir() else None


def owner(session: Session) -> str | None:
    """Charts from the watch folder belong to the first admin who can sign in."""
    admin = session.scalars(
        select(User)
        .where(User.is_admin.is_(True), User.disabled_at.is_(None))
        .order_by(User.created_at)
    ).first()
    return admin.id if admin is not None else None


def _candidates(root: Path, now: float) -> list[tuple[Path, str, int, float]]:
    found = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts):
            continue  # hidden files and folders (.DS_Store, .Recycle.Bin, …)
        if path.suffix.lower() not in KINDS or not path.is_file():
            continue
        stat = path.stat()
        if now - stat.st_mtime < SETTLE_SECONDS:
            continue
        found.append((path, relative.as_posix(), stat.st_size, stat.st_mtime))
    return found


def collect(
    session: Session, settings: Settings, now: float | None = None
) -> list[tuple[str, Path]]:
    """Make an import job for every new file; (job id, saved copy) for each. Quick:
    detection is left to the caller (:func:`detect`)."""
    from app.api.imports import register_job

    root = folder(settings)
    if root is None:
        return []
    who = owner(session)
    if who is None:
        return []  # no account yet: wait until setup is done
    now = time.time() if now is None else now
    seen = {row.path: row for row in session.scalars(select(WatchedFile))}
    known = {row.sha256 for row in seen.values()}
    limit = settings.import_max_upload_mb * 1024 * 1024
    made: list[tuple[str, Path]] = []
    for path, relative, size, mtime in _candidates(root, now):
        row = seen.get(relative)
        if row is not None and row.size == size and row.mtime == mtime:
            continue  # unchanged since the last look
        if size > limit:
            _remember(session, seen, relative, size, mtime, "", None, "too_large")
            continue
        digest = sha256_file(path)
        if digest in known:
            _remember(session, seen, relative, size, mtime, digest, None, "duplicate")
            continue
        ext, kind = KINDS[path.suffix.lower()]
        job_id = uuid.uuid4().hex
        job_dir = settings.imports_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        source = job_dir / f"source.{ext}"
        try:
            shutil.copyfile(path, source)
            page_count = pdf_page_count(source) if kind == "pdf" else 1
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            _remember(session, seen, relative, size, mtime, digest, None, "unreadable")
            known.add(digest)
            continue
        register_job(session, job_id, source, path.name, ext, kind, page_count, owner_id=who)
        _remember(session, seen, relative, size, mtime, digest, job_id, None)
        known.add(digest)
        made.append((job_id, source))
        logger.info("Watch folder: %s → import %s", relative, job_id)
    return made


def _remember(
    session: Session,
    seen: dict[str, WatchedFile],
    relative: str,
    size: int,
    mtime: float,
    digest: str,
    job_id: str | None,
    note: str | None,
) -> None:
    row = seen.get(relative)
    if row is None:
        row = WatchedFile(path=relative, size=size, mtime=mtime, sha256=digest)
        session.add(row)
        seen[relative] = row
    row.size, row.mtime, row.sha256 = size, mtime, digest or row.sha256
    if job_id is not None or row.job_id is None:
        row.job_id = job_id
    row.note = note
    session.commit()


def detect(made: list[tuple[str, Path]]) -> None:
    """Read each new chart, as an upload's detection does (slow: seconds per file)."""
    from app.api.imports import _run_auto_detection

    for job_id, source in made:
        _run_auto_detection(job_id, source)


def look(session_factory: Callable[[], Session], settings: Settings) -> int:
    """One look in the folder: new jobs made and read. Returns how many."""
    if STATUS.running:
        return 0
    STATUS.running = True
    try:
        with session_factory() as session:
            made = collect(session, settings)
        detect(made)
        STATUS.last_found = len(made)
        STATUS.last_error = None
        return len(made)
    except Exception as error:
        logger.exception("Watch folder look failed")
        STATUS.last_error = type(error).__name__
        return 0
    finally:
        STATUS.last_look = datetime.now(UTC)
        STATUS.running = False


async def run_watch_loop(session_factory: Callable[[], Session], settings: Settings) -> None:
    """A look at startup, then every ``watch_interval_minutes``; stops with the app."""
    try:
        while True:
            if folder(settings) is not None:
                await asyncio.to_thread(look, session_factory, settings)
            await asyncio.sleep(max(30.0, settings.watch_interval_minutes * 60))
    except asyncio.CancelledError:
        pass

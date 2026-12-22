"""StitchHaven: files seen in the watch folder (ADR 0033).

One row per file path. ``sha256`` makes sure a file is imported once, even when it is
renamed, moved or copied in again. Created by the ``0009_watch_folder`` migration.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import _utcnow


class WatchedFile(Base):
    __tablename__ = "watched_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    """Relative to the watch folder."""
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    mtime: Mapped[float] = mapped_column(Float, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    """The import job made from it; None for a copy of a file already imported, or
    once the job is removed."""
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    """Why it wasn't imported: ``duplicate``, ``too_large``, ``unreadable``, ``removed``."""
    seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

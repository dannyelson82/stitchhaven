"""StitchHaven: chart storage additions (SPEC-ADDENDUM-2026-12 §2, ADR 0004).

New tables live here; new columns on inherited tables are in ``app/models.py``,
marked "StitchHaven:". Every table is created by an Alembic migration
(``0007_chart_storage``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import _utcnow


class ThreadCatalogue(Base):
    """One thread colour (shared by all charts). Colour master value is CIELAB (D65).

    ``cal_*`` hold the calibrated correction from the "match to my card" screen
    (addendum §3); when present they win over the master value everywhere.
    """

    __tablename__ = "thread_catalogue"
    __table_args__ = (UniqueConstraint("brand", "code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    lab_l: Mapped[float] = mapped_column(Float, nullable=False)
    lab_a: Mapped[float] = mapped_column(Float, nullable=False)
    lab_b: Mapped[float] = mapped_column(Float, nullable=False)
    srgb_hex: Mapped[str] = mapped_column(String(7), nullable=False)
    p3: Mapped[str | None] = mapped_column(String(64), nullable=True)
    """Display P3 components as "r g b" (0..1), derived from Lab."""
    cal_l: Mapped[float | None] = mapped_column(Float, nullable=True)
    cal_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    cal_b: Mapped[float | None] = mapped_column(Float, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ParkingMark(Base):
    """A parked thread: colour, cell and which corner the needle waits in."""

    __tablename__ = "parking_marks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pattern_id: Mapped[str] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    palette_index: Mapped[int] = mapped_column(Integer, nullable=False)
    row: Mapped[int] = mapped_column(Integer, nullable=False)
    col: Mapped[int] = mapped_column(Integer, nullable=False)
    corner: Mapped[str] = mapped_column(String(2), nullable=False, default="tl")
    """One of tl, tr, bl, br."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class UnpickFlag(Base):
    """A stitch (or backstitch segment / knot) marked "to unpick", with an optional note."""

    __tablename__ = "unpick_flags"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pattern_id: Mapped[str] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    layer: Mapped[str] = mapped_column(String(16), nullable=False, default="full")
    """Same index spaces as ``ProgressOp.layer`` (full, half, quarter, slot, backstitch, knot)."""
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class StitchSession(Base):
    """A stitching session (timer): start, end and how many stitches it covered.

    Named ``stitch_sessions`` so it is never confused with login sessions.
    """

    __tablename__ = "stitch_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pattern_id: Mapped[str] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stitch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    device: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ChartSource(Base):
    """One source file of a chart (multi-PDF charts and stitch-along parts)."""

    __tablename__ = "chart_sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pattern_id: Mapped[str] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    part_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    area_x: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    area_y: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    area_width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    area_height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class Design(Base):
    """A Create-mode design (addendum §4): the source image and every setting."""

    __tablename__ = "designs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    """Original image, relative to the data directory."""
    crop_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    background_mask: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    protect_mask: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    fabric_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    preset: Mapped[str] = mapped_column(String(32), nullable=False, default="classic")
    settings_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    quality_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    pattern_id: Mapped[str | None] = mapped_column(
        ForeignKey("patterns.id", ondelete="SET NULL"), nullable=True
    )
    """The chart made from this design by "Start stitching", if any."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class DesignVersion(Base):
    """One saved edit of a design: the full grid and palette at that point."""

    __tablename__ = "design_versions"
    __table_args__ = (UniqueConstraint("design_id", "version"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    design_id: Mapped[str] = mapped_column(
        ForeignKey("designs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    layer_full: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    layers_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    """Other layers (half, slots, backstitch, knots) as JSON with base64 blobs."""
    palette_json: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class StashItem(Base):
    """Threads a person owns."""

    __tablename__ = "stash"
    __table_args__ = (UniqueConstraint("owner_id", "brand", "code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    brand: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    skeins: Mapped[float] = mapped_column(Float, nullable=False, default=0)


class SymbolMemory(Base):
    """ "Remember my symbols": the symbol a person likes for a thread."""

    __tablename__ = "symbol_memory"
    __table_args__ = (UniqueConstraint("owner_id", "brand", "code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    brand: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(8), nullable=False)


class UserSetting(Base):
    """Per-person settings (day ends at, theme, waste %), one row per key."""

    __tablename__ = "user_settings"
    __table_args__ = (UniqueConstraint("owner_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


__all__ = [
    "ChartSource",
    "Design",
    "DesignVersion",
    "ParkingMark",
    "StashItem",
    "StitchSession",
    "SymbolMemory",
    "ThreadCatalogue",
    "UnpickFlag",
    "UserSetting",
]

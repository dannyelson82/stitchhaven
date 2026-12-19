"""Full data backup/restore (Lot 8, specification §7.5).

Distinct from the `.cshp` export (`app/export_cshp.py`, Lot 2), which only
covers a single pattern: this one covers the whole instance — all patterns,
their palette, their grid, their progress, the `progress_events` log
(without which the activity history, §11, would vanish on restore), and the
reusable recipes (Lot 6). JSON format (not a ZIP archive like `.cshp`): that
is what the settings' "Export (.json)" button already announces (§7.5,
frozen when the mockups were ported), and a user who only has their phone
must be able to open/inspect it with no extra tool. Binary fields follow the
same base64 convention as the rest of the API (`app/codec.py`), never the
raw bytes of a ZIP.

Deliberately out of scope: ``ImportJob`` (transient state of an import
wizard in progress, never durable data — see `app/models.py`) and
``AppMeta`` (internal bookkeeping, not user data).

A restore is a **full replacement**, never a merge: that is the expected
semantics of a "restore" (as opposed to an "import"), and it avoids any
ambiguity about conflicting identifiers.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.codec import base64_to_bytes, bytes_to_base64
from app.models import Grid, PaletteEntry, Pattern, Progress, ProgressEvent, Recipe
from app.schemas import (
    BackupDocument,
    BackupGrid,
    BackupPaletteEntry,
    BackupPattern,
    BackupProgress,
    BackupProgressEvent,
    BackupRecipe,
    BackupRestoreSummary,
)

FORMAT: Literal["csh-backup"] = "csh-backup"
FORMAT_VERSION = 1


class BackupFormatError(ValueError):
    """The document provided is not a recognised CrossStitchHelper backup, or
    is a format version this instance cannot read.

    Carries `code`/`params` rather than an already formatted message —
    translated on the client (translation audit, Lot 8), see
    `app/schemas.py::ApiErrorDetail` and `app/api/backup.py`."""

    def __init__(self, code: str, **params: str | int) -> None:
        self.code = code
        self.params: dict[str, str | int] = params
        super().__init__(code)


def build_backup(session: Session) -> BackupDocument:
    patterns = (
        session.execute(
            select(Pattern).options(
                selectinload(Pattern.palette_entries),
                selectinload(Pattern.grid),
                selectinload(Pattern.progress),
            )
        )
        .scalars()
        .all()
    )

    events_by_pattern: dict[str, list[ProgressEvent]] = {}
    for event in session.execute(select(ProgressEvent).order_by(ProgressEvent.id)).scalars():
        events_by_pattern.setdefault(event.pattern_id, []).append(event)

    recipes = session.execute(select(Recipe).order_by(Recipe.created_at)).scalars().all()

    return BackupDocument(
        format=FORMAT,
        format_version=FORMAT_VERSION,
        generated_at=datetime.now(UTC),
        patterns=[
            _dump_pattern(pattern, events_by_pattern.get(pattern.id, [])) for pattern in patterns
        ],
        recipes=[_dump_recipe(recipe) for recipe in recipes],
    )


# StitchHaven: columns added by migration 0007, copied as-is (blobs as base64).
_PATTERN_EXTRAS = (
    "fabric_type",
    "fabric_over_two",
    "fabric_name",
    "fabric_lab_l",
    "fabric_lab_a",
    "fabric_lab_b",
)
_PALETTE_EXTRAS = ("blend_brand", "blend_code", "blend_strands")
_GRID_BLOB_EXTRAS = ("layer_half_dir", "layer_slots")
_PROGRESS_EXTRAS = ("last_row", "last_col", "last_at")
_EVENT_EXTRAS = ("device", "source", "counts_for_today")


def _extras(row: object, names: tuple[str, ...]) -> dict[str, Any]:
    return {name: getattr(row, name) for name in names}


def _blob_extras(row: object, names: tuple[str, ...]) -> dict[str, Any]:
    values = {name: getattr(row, name) for name in names}
    return {k: bytes_to_base64(v) if v is not None else None for k, v in values.items()}


def _unblob(data: object, names: tuple[str, ...]) -> dict[str, Any]:
    values = {name: getattr(data, name) for name in names}
    return {k: base64_to_bytes(v) if v is not None else None for k, v in values.items()}


def _dump_pattern(pattern: Pattern, events: list[ProgressEvent]) -> BackupPattern:
    return BackupPattern(
        **_extras(pattern, _PATTERN_EXTRAS),
        id=pattern.id,
        owner_id=pattern.owner_id,
        name=pattern.name,
        source_filename=pattern.source_filename,
        source_sha256=pattern.source_sha256,
        width=pattern.width,
        height=pattern.height,
        fabric_count=pattern.fabric_count,
        created_at=pattern.created_at,
        updated_at=pattern.updated_at,
        import_config_json=pattern.import_config_json,
        recipe_id=pattern.recipe_id,
        notes=pattern.notes,
        palette=[_dump_palette_entry(entry) for entry in pattern.palette_entries],
        grid=_dump_grid(pattern.grid) if pattern.grid is not None else None,
        progress=_dump_progress(pattern.progress) if pattern.progress is not None else None,
        progress_events=[_dump_event(event) for event in events],
    )


def _dump_palette_entry(entry: PaletteEntry) -> BackupPaletteEntry:
    return BackupPaletteEntry(
        id=entry.id,
        index_in_grid=entry.index_in_grid,
        brand=entry.brand,
        code=entry.code,
        name=entry.name,
        rgb_hex=entry.rgb_hex,
        symbol_key=entry.symbol_key,
        symbol_svg=entry.symbol_svg,
        strands_full=entry.strands_full,
        strands_back=entry.strands_back,
        count_full=entry.count_full,
        count_half=entry.count_half,
        count_quarter=entry.count_quarter,
        count_french=entry.count_french,
        count_beads=entry.count_beads,
        backstitch_length_cm=entry.backstitch_length_cm,
        **_extras(entry, _PALETTE_EXTRAS),
    )


def _dump_grid(grid: Grid) -> BackupGrid:
    return BackupGrid(
        layer_full=bytes_to_base64(grid.layer_full),
        layer_half=bytes_to_base64(grid.layer_half) if grid.layer_half is not None else None,
        layer_quarter=bytes_to_base64(grid.layer_quarter)
        if grid.layer_quarter is not None
        else None,
        backstitch_json=grid.backstitch_json,
        french_knots_json=grid.french_knots_json,
        encoding=grid.encoding,
        version=grid.version,
        **_blob_extras(grid, _GRID_BLOB_EXTRAS),
    )


def _dump_progress(progress: Progress) -> BackupProgress:
    return BackupProgress(
        bitmap=bytes_to_base64(progress.bitmap),
        bitmap_half=bytes_to_base64(progress.bitmap_half)
        if progress.bitmap_half is not None
        else None,
        bitmap_quarter=bytes_to_base64(progress.bitmap_quarter)
        if progress.bitmap_quarter is not None
        else None,
        bitmap_backstitch=bytes_to_base64(progress.bitmap_backstitch)
        if progress.bitmap_backstitch is not None
        else None,
        bitmap_knots=bytes_to_base64(progress.bitmap_knots)
        if progress.bitmap_knots is not None
        else None,
        version=progress.version,
        stitched_count=progress.stitched_count,
        updated_at=progress.updated_at,
        **_blob_extras(progress, ("bitmap_slots",)),
        **_extras(progress, _PROGRESS_EXTRAS),
    )


def _dump_event(event: ProgressEvent) -> BackupProgressEvent:
    return BackupProgressEvent(
        id=event.id,
        ts=event.ts,
        ops_json=event.ops_json,
        version_after=event.version_after,
        **_extras(event, _EVENT_EXTRAS),
    )


def _dump_recipe(recipe: Recipe) -> BackupRecipe:
    return BackupRecipe(
        id=recipe.id,
        fingerprint=recipe.fingerprint,
        label=recipe.label,
        grid_type=recipe.grid_type,
        config_json=recipe.config_json,
        created_at=recipe.created_at,
        usage_count=recipe.usage_count,
    )


def restore_backup(session: Session, document: BackupDocument) -> BackupRestoreSummary:
    if document.format != FORMAT:
        raise BackupFormatError("backup_unexpected_format", got=document.format, expected=FORMAT)
    if document.format_version != FORMAT_VERSION:
        raise BackupFormatError(
            "backup_unsupported_version",
            got=document.format_version,
            expected=FORMAT_VERSION,
        )

    # Deleting the patterns cascades in SQLite (`PRAGMA foreign_keys=ON`,
    # `app/db.py`) to their palette, grid, progress and associated event log
    # — never a special case to write here.
    session.execute(delete(Pattern))
    session.execute(delete(Recipe))

    for pattern_data in document.patterns:
        insert_backup_pattern(session, pattern_data)

    for recipe_data in document.recipes:
        session.add(
            Recipe(
                id=recipe_data.id,
                fingerprint=recipe_data.fingerprint,
                label=recipe_data.label,
                grid_type=recipe_data.grid_type,
                config_json=recipe_data.config_json,
                created_at=recipe_data.created_at,
                usage_count=recipe_data.usage_count,
            )
        )

    session.commit()

    return BackupRestoreSummary(
        patterns_count=len(document.patterns),
        recipes_count=len(document.recipes),
        progress_events_count=sum(len(p.progress_events) for p in document.patterns),
    )


def insert_backup_pattern(session: Session, pattern_data: BackupPattern) -> None:
    """Add one backed-up pattern with its palette, grid, progress and events.

    StitchHaven: moved out of `restore_backup` so the `.stitchhaven` file
    (`app/stitchhaven_file.py`) reuses it; the body is unchanged.
    """
    pattern = Pattern(
        id=pattern_data.id,
        owner_id=pattern_data.owner_id,
        name=pattern_data.name,
        source_filename=pattern_data.source_filename,
        source_sha256=pattern_data.source_sha256,
        width=pattern_data.width,
        height=pattern_data.height,
        fabric_count=pattern_data.fabric_count,
        created_at=pattern_data.created_at,
        updated_at=pattern_data.updated_at,
        import_config_json=pattern_data.import_config_json,
        recipe_id=pattern_data.recipe_id,
        notes=pattern_data.notes,
        **_extras(pattern_data, _PATTERN_EXTRAS),
    )
    session.add(pattern)

    for entry in pattern_data.palette:
        session.add(
            PaletteEntry(
                id=entry.id,
                pattern_id=pattern.id,
                index_in_grid=entry.index_in_grid,
                brand=entry.brand,
                code=entry.code,
                name=entry.name,
                rgb_hex=entry.rgb_hex,
                symbol_key=entry.symbol_key,
                symbol_svg=entry.symbol_svg,
                strands_full=entry.strands_full,
                strands_back=entry.strands_back,
                count_full=entry.count_full,
                count_half=entry.count_half,
                count_quarter=entry.count_quarter,
                count_french=entry.count_french,
                count_beads=entry.count_beads,
                backstitch_length_cm=entry.backstitch_length_cm,
                **_extras(entry, _PALETTE_EXTRAS),
            )
        )

    if pattern_data.grid is not None:
        grid = pattern_data.grid
        session.add(
            Grid(
                pattern_id=pattern.id,
                layer_full=base64_to_bytes(grid.layer_full),
                layer_half=base64_to_bytes(grid.layer_half)
                if grid.layer_half is not None
                else None,
                layer_quarter=base64_to_bytes(grid.layer_quarter)
                if grid.layer_quarter is not None
                else None,
                backstitch_json=grid.backstitch_json,
                french_knots_json=grid.french_knots_json,
                encoding=grid.encoding,
                version=grid.version,
                **_unblob(grid, _GRID_BLOB_EXTRAS),
            )
        )

    if pattern_data.progress is not None:
        progress = pattern_data.progress
        session.add(
            Progress(
                pattern_id=pattern.id,
                bitmap=base64_to_bytes(progress.bitmap),
                bitmap_half=base64_to_bytes(progress.bitmap_half)
                if progress.bitmap_half is not None
                else None,
                bitmap_quarter=base64_to_bytes(progress.bitmap_quarter)
                if progress.bitmap_quarter is not None
                else None,
                bitmap_backstitch=base64_to_bytes(progress.bitmap_backstitch)
                if progress.bitmap_backstitch is not None
                else None,
                bitmap_knots=base64_to_bytes(progress.bitmap_knots)
                if progress.bitmap_knots is not None
                else None,
                version=progress.version,
                stitched_count=progress.stitched_count,
                updated_at=progress.updated_at,
                **_unblob(progress, ("bitmap_slots",)),
                **_extras(progress, _PROGRESS_EXTRAS),
            )
        )

    for event in pattern_data.progress_events:
        session.add(
            ProgressEvent(
                id=event.id or None,  # StitchHaven: 0 = let the database number it
                pattern_id=pattern.id,
                ts=event.ts,
                ops_json=event.ops_json,
                version_after=event.version_after,
                **_extras(event, _EVENT_EXTRAS),
            )
        )

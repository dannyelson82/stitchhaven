"""StitchHaven: the `.stitchhaven` chart file (phase 0.3, Addendum §2).

One chart with everything needed to carry on stitching elsewhere: details,
fabric, palette, every grid layer, backstitch and knots, progress and the
full history of marks. It is a zip that any tool can open:

- ``manifest.json``  format name and version, app version, the chart's details
  (``chart``), palette, the list of binary files and progress counters.
- ``layers/*.bin``   grid layers, raw bytes as stored (uint16 little-endian per
  cell; ``half_dir`` one byte per cell; ``slots`` four uint16 per cell).
- ``backstitch.json``, ``knots.json``
- ``progress/*.bin`` progress bitmaps, one bit per cell, slot or element.
- ``events.json``    the history of marks (for statistics and undo).
- ``README.txt``

The manifest's ``format_version`` lets later versions keep opening old files.
Importing always creates a new chart; it never replaces one.

Built on the whole-server backup (`app/backup.py`): a file holds exactly one
`BackupPattern`, so both stay in step when columns are added.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.backup import _dump_pattern, insert_backup_pattern
from app.codec import base64_to_bytes, bytes_to_base64
from app.models import Pattern, ProgressEvent, Recipe

FORMAT = "stitchhaven"
FORMAT_VERSION = 1
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_ENTRIES = 64

_GRID_FILES = {
    "layer_full": "layers/full.bin",
    "layer_half": "layers/half.bin",
    "layer_quarter": "layers/quarter.bin",
    "layer_half_dir": "layers/half_dir.bin",
    "layer_slots": "layers/slots.bin",
}
_PROGRESS_FILES = {
    "bitmap": "progress/full.bin",
    "bitmap_half": "progress/half.bin",
    "bitmap_quarter": "progress/quarter.bin",
    "bitmap_backstitch": "progress/backstitch.bin",
    "bitmap_knots": "progress/knots.bin",
    "bitmap_slots": "progress/slots.bin",
}

_README = """StitchHaven chart file (.stitchhaven), format version {version}

A zip archive with one cross-stitch chart and your progress. Open
manifest.json first: it lists every other file and how to read it.
Grid layers are little-endian 16-bit numbers, row by row; 0 is empty,
otherwise the 1-based position in manifest.json -> palette. Progress files
hold one bit per cell (least significant bit first).
"""


class StitchHavenFileError(ValueError):
    """Not a readable `.stitchhaven` file; ``reason`` is shown to the user."""


def build_stitchhaven_file(
    pattern: Pattern, events: list[ProgressEvent], app_version: str
) -> bytes:
    dumped = _dump_pattern(pattern, events).model_dump(mode="json")
    grid = dumped.pop("grid") or {}
    progress = dumped.pop("progress") or {}
    palette = dumped.pop("palette")
    history = dumped.pop("progress_events")
    files: dict[str, bytes] = {}
    for key, name in _GRID_FILES.items():
        if grid.get(key) is not None:
            files[name] = base64_to_bytes(grid.pop(key))
        grid.pop(key, None)
    for key, name in _PROGRESS_FILES.items():
        if progress.get(key) is not None:
            files[name] = base64_to_bytes(progress.pop(key))
        progress.pop(key, None)
    backstitch = grid.pop("backstitch_json", "[]")
    knots = grid.pop("french_knots_json", "[]")
    manifest = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "app_version": app_version,
        "exported_at": datetime.now(UTC).isoformat(),
        "chart": dumped,
        "palette": palette,
        "grid": grid,  # encoding and version
        "progress": progress,  # counters, last stitch
        "files": sorted(files),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("README.txt", _README.format(version=FORMAT_VERSION))
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("backstitch.json", backstitch)
        archive.writestr("knots.json", knots)
        archive.writestr("events.json", json.dumps(history, ensure_ascii=False))
    return buffer.getvalue()


def _read_zip(data: bytes) -> dict[str, bytes]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise StitchHavenFileError("it isn't a zip archive") from error
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise StitchHavenFileError("it has too many files inside")
    if sum(info.file_size for info in infos) > MAX_FILE_BYTES:
        raise StitchHavenFileError("it is too large once unpacked")
    out: dict[str, bytes] = {}
    for info in infos:
        if info.is_dir():
            continue
        with archive.open(info) as handle:
            # Never trust the declared size alone (zip bombs).
            content = handle.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise StitchHavenFileError("it is too large once unpacked")
        out[info.filename] = content
    return out


def _json(files: dict[str, bytes], name: str, default: Any) -> Any:
    if name not in files:
        return default
    try:
        return json.loads(files[name].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StitchHavenFileError(f"{name} is damaged") from error


def import_stitchhaven_file(session: Session, data: bytes, owner_id: str | None) -> Pattern:
    """Create a new chart from a `.stitchhaven` file (new ids; nothing replaced)."""
    from app.schemas import BackupPattern  # noqa: PLC0415 (import cycle with app.backup)

    files = _read_zip(data)
    manifest = _json(files, "manifest.json", None)
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise StitchHavenFileError("it isn't a StitchHaven chart file")
    version = manifest.get("format_version")
    if not isinstance(version, int) or version < 1:
        raise StitchHavenFileError("its format version is missing")
    if version > FORMAT_VERSION:
        raise StitchHavenFileError(
            f"it was made by a newer StitchHaven (format {version}); update this server first"
        )
    chart = dict(manifest.get("chart") or {})
    grid = dict(manifest.get("grid") or {})
    progress = dict(manifest.get("progress") or {})
    for key, name in _GRID_FILES.items():
        if name in files:
            grid[key] = bytes_to_base64(files[name])
    for key, name in _PROGRESS_FILES.items():
        if name in files:
            progress[key] = bytes_to_base64(files[name])
    if "layer_full" not in grid:
        raise StitchHavenFileError("its grid is missing")
    grid["backstitch_json"] = json.dumps(_json(files, "backstitch.json", []))
    grid["french_knots_json"] = json.dumps(_json(files, "knots.json", []))
    events = _json(files, "events.json", [])
    if not isinstance(events, list):
        raise StitchHavenFileError("events.json is damaged")
    new_id = uuid.uuid4().hex
    chart.update(
        id=new_id,
        owner_id=owner_id,
        palette=[{**entry, "id": uuid.uuid4().hex} for entry in manifest.get("palette") or []],
        grid=grid,
        progress=progress if "bitmap" in progress else None,
        # id 0: the database numbers the events (`insert_backup_pattern`).
        progress_events=[{**event, "id": 0} for event in events if isinstance(event, dict)],
    )
    if chart.get("recipe_id") and session.get(Recipe, chart["recipe_id"]) is None:
        chart["recipe_id"] = None
    try:
        pattern_data = BackupPattern.model_validate(chart)
    except ValidationError as error:
        raise StitchHavenFileError("its chart details are damaged") from error
    _check_sizes(pattern_data)
    insert_backup_pattern(session, pattern_data)
    session.flush()
    pattern = session.get(Pattern, new_id)
    assert pattern is not None
    return pattern


def _check_sizes(data: Any) -> None:
    cells = data.width * data.height
    if not (0 < data.width <= 1000 and 0 < data.height <= 1000):
        raise StitchHavenFileError("its chart size is impossible")
    grid = data.grid
    expected = {
        "layer_full": cells * 2,
        "layer_half": cells * 2,
        "layer_quarter": cells * 2,
        "layer_half_dir": cells,
        "layer_slots": cells * 8,
    }
    for key, size in expected.items():
        value = getattr(grid, key)
        if value is not None and len(base64_to_bytes(value)) != size:
            raise StitchHavenFileError(f"its {key.removeprefix('layer_')} layer has the wrong size")
    if data.progress is not None and len(base64_to_bytes(data.progress.bitmap)) != (cells + 7) // 8:
        raise StitchHavenFileError("its progress has the wrong size")

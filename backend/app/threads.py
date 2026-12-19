"""StitchHaven thread catalogue (phase 0.5, ADR 0009, COLOUR.md).

The shipped lists (``app/data/threads``) are loaded into ``thread_catalogue`` at
startup. Master colours come from the files; a person's calibration (``cal_*``)
is kept in the database and mirrored to a readable CSV in the data folder,
with a changelog line each time it changes.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.colour import Lab, delta_e_2000, lab_to_srgb_hex, p3_string
from app.models import PaletteEntry
from app.models_stitch import ThreadCatalogue
from app.schemas import PaletteEntryOut

DATA = Path(__file__).resolve().parent / "data" / "threads"
BRAND_FILES = {"DMC": "dmc.csv", "Anchor": "anchor.csv"}


@dataclass(frozen=True)
class ShippedThread:
    brand: str
    code: str
    name: str
    hex: str
    lab: Lab


@dataclass(frozen=True)
class Conversion:
    brand: str
    code: str
    confidence: str


def canonical_brand(brand: str) -> str | None:
    for known in BRAND_FILES:
        if known.lower() == brand.strip().lower():
            return known
    return None


@lru_cache(maxsize=1)
def source_label() -> str:
    info = json.loads((DATA / "source.json").read_text(encoding="utf-8"))
    return f"{info['source']}@{info['commit'][:12]} ({info['licence']})"


@lru_cache(maxsize=4)
def shipped(brand: str) -> tuple[ShippedThread, ...]:
    rows = []
    with (DATA / BRAND_FILES[brand]).open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            lab = (float(row["lab_l"]), float(row["lab_a"]), float(row["lab_b"]))
            hex_colour = "#{:02x}{:02x}{:02x}".format(int(row["r"]), int(row["g"]), int(row["b"]))
            rows.append(ShippedThread(brand, row["code"], row["name"], hex_colour, lab))
    return tuple(rows)


@lru_cache(maxsize=1)
def conversions() -> dict[tuple[str, str], tuple[Conversion, ...]]:
    table: dict[tuple[str, str], list[Conversion]] = {}
    with (DATA / "conversions.csv").open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            key = (row["from_brand"], row["from_code"].lower())
            table.setdefault(key, []).append(
                Conversion(row["to_brand"], row["to_code"], row["confidence"])
            )
    return {key: tuple(value) for key, value in table.items()}


def seed_thread_catalogue(session: Session) -> int:
    """Adds missing shipped threads and refreshes master values; keeps calibration.

    Returns how many rows were added or changed. Safe to run on every start.
    """
    existing = {
        (row.brand, row.code): row for row in session.execute(select(ThreadCatalogue)).scalars()
    }
    changed = 0
    source = source_label()
    for brand in BRAND_FILES:
        for thread in shipped(brand):
            row = existing.get((brand, thread.code))
            light, a, b = thread.lab
            if row is None:
                session.add(
                    ThreadCatalogue(
                        brand=brand,
                        code=thread.code,
                        name=thread.name,
                        lab_l=light,
                        lab_a=a,
                        lab_b=b,
                        srgb_hex=thread.hex,
                        p3=p3_string(thread.lab),
                        source=source,
                    )
                )
                changed += 1
            elif (row.lab_l, row.lab_a, row.lab_b, row.name, row.source) != (
                light,
                a,
                b,
                thread.name,
                source,
            ):
                row.lab_l, row.lab_a, row.lab_b = light, a, b
                row.name = thread.name
                row.srgb_hex = thread.hex
                row.p3 = p3_string(thread.lab)
                row.source = source
                changed += 1
    session.commit()
    return changed


def master_lab(row: ThreadCatalogue) -> Lab:
    return (row.lab_l, row.lab_a, row.lab_b)


def effective_lab(row: ThreadCatalogue) -> Lab:
    """The colour to use everywhere: the calibration when there is one."""
    if row.cal_l is not None and row.cal_a is not None and row.cal_b is not None:
        return (row.cal_l, row.cal_a, row.cal_b)
    return master_lab(row)


def effective_hex(row: ThreadCatalogue) -> str:
    return lab_to_srgb_hex(effective_lab(row)) if row.cal_l is not None else row.srgb_hex


def effective_p3(row: ThreadCatalogue) -> str:
    return p3_string(effective_lab(row)) if row.cal_l is not None else (row.p3 or "")


def calibrated_rows(session: Session, brand: str) -> dict[str, ThreadCatalogue]:
    """Calibrated threads of one brand, by lower-case code."""
    rows = session.execute(
        select(ThreadCatalogue).where(
            ThreadCatalogue.brand == brand, ThreadCatalogue.cal_l.is_not(None)
        )
    ).scalars()
    return {row.code.lower(): row for row in rows}


def nearest(
    session: Session, brand: str, lab: Lab, limit: int = 3
) -> list[tuple[ThreadCatalogue, float]]:
    rows = session.execute(select(ThreadCatalogue).where(ThreadCatalogue.brand == brand)).scalars()
    scored = sorted(
        ((row, delta_e_2000(lab, effective_lab(row))) for row in rows), key=lambda x: x[1]
    )
    return scored[:limit]


def write_calibration_file(session: Session, folder: Path, change: str) -> Path:
    """Mirrors every calibration to ``calibration/threads.csv`` and logs the change."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "threads.csv"
    rows = session.execute(
        select(ThreadCatalogue)
        .where(ThreadCatalogue.cal_l.is_not(None))
        .order_by(ThreadCatalogue.brand, ThreadCatalogue.code)
    ).scalars()
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(
            [
                "brand",
                "code",
                "name",
                "original_l",
                "original_a",
                "original_b",
                "corrected_l",
                "corrected_a",
                "corrected_b",
                "checked_at",
                "checked_by",
                "notes",
            ]
        )
        for row in rows:
            out.writerow(
                [
                    row.brand,
                    row.code,
                    row.name,
                    f"{row.lab_l:.2f}",
                    f"{row.lab_a:.2f}",
                    f"{row.lab_b:.2f}",
                    f"{row.cal_l:.2f}",
                    f"{row.cal_a:.2f}",
                    f"{row.cal_b:.2f}",
                    row.checked_at.isoformat() if row.checked_at else "",
                    row.checked_by or "",
                    row.notes or "",
                ]
            )
    with (folder / "CHANGELOG.md").open("a", encoding="utf-8") as fh:
        fh.write(f"- {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} UTC: {change}\n")
    return path


def calibrated_palette(session: Session, entries: list[PaletteEntry]) -> list[PaletteEntryOut]:
    """Palette for the web app: calibrated threads replace the chart's own colour."""
    out = [PaletteEntryOut.model_validate(entry) for entry in entries]
    by_brand: dict[str, dict[str, ThreadCatalogue]] = {}
    for item in out:
        brand = canonical_brand(item.brand)
        if brand is None:
            continue
        if brand not in by_brand:
            by_brand[brand] = calibrated_rows(session, brand)
        row = by_brand[brand].get(item.code.lower())
        if row is not None:
            item.rgb_hex = effective_hex(row)
            item.p3 = effective_p3(row)
    return out

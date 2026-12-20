"""The importers StitchHaven knows about (addendum §7).

File adapters are listed but unavailable until real sample files exist: each one is
built and tested only against files exported from the owner's own apps. Pattern Keeper
is ready (ADR 0017).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["picture", "file"]


@dataclass(frozen=True)
class Source:
    id: str
    kind: Kind
    available: bool


SOURCES: tuple[Source, ...] = (
    Source("screenshot", "picture", True),
    Source("paper", "picture", True),
    Source("pattern-keeper", "file", True),
    Source("markup-rxp", "file", False),
    Source("cross-stitch-saga", "file", False),
    Source("stitchhub", "file", False),
    Source("evenweave", "file", False),
)

PICTURE_SOURCES = tuple(s.id for s in SOURCES if s.kind == "picture")


def event_source(source_id: str) -> str:
    """The label stored on progress events made by an import."""
    return f"import:{source_id}"

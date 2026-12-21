"""StitchHaven: versioned AI prompts with JSON-schema answers (SPEC §6.1).

Each prompt is ``<name>.v<N>.txt`` with ``<name>.v<N>.schema.json`` next to it. A new
wording gets a new version, so cached answers and recorded test answers stay honest.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str
    schema: dict[str, Any]

    @property
    def id(self) -> str:
        return f"{self.name}.v{self.version}"


@cache
def prompt(name: str, version: int) -> Prompt:
    base = f"{name}.v{version}"
    schema = json.loads((HERE / f"{base}.schema.json").read_text())
    return Prompt(name, version, (HERE / f"{base}.txt").read_text().strip(), schema)

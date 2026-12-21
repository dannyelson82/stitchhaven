"""StitchHaven: AI answers cached by (input, step, model, prompt version) (SPEC §6 rule 4),
as small JSON files in the data folder, so asking twice costs nothing."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.config import get_settings


def key(*parts: bytes | str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        data = part.encode() if isinstance(part, str) else part
        digest.update(len(data).to_bytes(8, "little"))
        digest.update(data)
    return digest.hexdigest()


def _path(name: str) -> Path:
    return get_settings().data_dir / "ai-cache" / name[:2] / f"{name}.json"


def get(name: str) -> dict[str, Any] | None:
    try:
        data = json.loads(_path(name).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def put(name: str, value: dict[str, Any]) -> None:
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)

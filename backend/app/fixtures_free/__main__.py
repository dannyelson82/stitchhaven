"""Write the free test charts: ``python -m app.fixtures_free [folder]`` (in ``backend/``).

The default folder is the repository's ``fixtures/free/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

from app.fixtures_free import type_a, type_c, type_e

FOLDER = Path(__file__).resolve().parents[3] / "fixtures" / "free"
FILES = {
    "type-a.pdf": lambda p: type_a.write(p),
    "type-c-overlay.pdf": lambda p: type_c.write(p, "overlay"),
    "type-c-framed.pdf": lambda p: type_c.write(p, "framed"),
    "type-e.pdf": lambda p: type_e.write(p),
}


def main(folder: Path = FOLDER) -> list[Path]:
    written = []
    for name, make in FILES.items():
        make(folder / name)
        written.append(folder / name)
    return written


if __name__ == "__main__":
    for path in main(Path(sys.argv[1]) if len(sys.argv) > 1 else FOLDER):
        print(path)

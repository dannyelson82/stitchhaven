"""Regenerate app/data/threads/*.csv from a stitchx checkout (phase 0.5).

Usage: python scripts/import_stitchx_threads.py PATH_TO_STITCHX

stitchx (ISC licence) keeps its thread lists as JavaScript arrays; this script
reads them with regular expressions (nothing is executed), converts each sRGB
value to Lab (D65) and writes readable CSV files. See app/data/threads/README.md.
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.colour import srgb_to_lab  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "app" / "data" / "threads"
ROW = re.compile(r'\[\s*"([^"]+)"\s*,\s*"([^"]*)"\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]')
CONV = re.compile(
    r'"(dmc|anchor):([^"]+)"\s*:\s*\{\s*(dmc|anchor)\s*:\s*\{\s*id:\s*"([^"]+)"\s*,'
    r'\s*confidence:\s*"([^"]+)"'
)


def _rows(text: str) -> list[tuple[str, str, int, int, int]]:
    return [(c, n, int(r), int(g), int(b)) for c, n, r, g, b in ROW.findall(text)]


def _write(path: Path, rows: list[tuple[str, str, int, int, int]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(["code", "name", "r", "g", "b", "lab_l", "lab_a", "lab_b"])
        for code, name, r, g, b in rows:
            lab = srgb_to_lab((r, g, b))
            out.writerow([code, name, r, g, b, *(f"{round(v, 2) + 0.0:.2f}" for v in lab)])


def main(stitchx: Path) -> None:
    commit = subprocess.run(
        ["git", "-C", str(stitchx), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    dmc_text = (stitchx / "dmc-data.js").read_text(encoding="utf-8")
    dmc_raw = dmc_text[dmc_text.index("const DMC_RAW") :]
    dmc = _rows(dmc_raw[: dmc_raw.index("];") + 2])
    anchor_text = (stitchx / "anchor-data.js").read_text(encoding="utf-8")
    anchor_raw = anchor_text[anchor_text.index("const ANCHOR_RAW") :]
    anchor = _rows(anchor_raw[: anchor_raw.index("];") + 2])
    conversions = CONV.findall((stitchx / "thread-conversions.js").read_text(encoding="utf-8"))
    _write(OUT / "dmc.csv", dmc)
    _write(OUT / "anchor.csv", anchor)
    with (OUT / "conversions.csv").open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(["from_brand", "from_code", "to_brand", "to_code", "confidence"])
        for fb, fc, tb, tc, conf in conversions:
            out.writerow(
                [
                    fb.upper() if fb == "dmc" else "Anchor",
                    fc,
                    tb.upper() if tb == "dmc" else "Anchor",
                    tc,
                    conf,
                ]
            )
    (OUT / "source.json").write_text(
        json.dumps(
            {
                "source": "stitchx",
                "commit": commit,
                "licence": "ISC",
                "dmc": len(dmc),
                "anchor": len(anchor),
                "conversions": len(conversions),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"dmc {len(dmc)}, anchor {len(anchor)}, conversions {len(conversions)} ({commit[:8]})")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

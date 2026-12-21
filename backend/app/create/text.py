"""Create mode: keep lettering readable (ADR 0029).

Small lettering came out garbled: thin strokes were averaged with the background into a
third colour, then the tidy-up steps (merging small patches, removing lone stitches)
ate them. Here:

1. The text finder already bundled for imports (RapidOCR, on the CPU) finds the lines
   of text in the picture. A line counts only if it reads as at least two letters or
   digits with good confidence (so a tree or a shirt fold isn't "text").
2. Each line is looked at in the full-size picture, not the shrunk one, and split into
   its two colours (letters and the background behind them). A line that isn't mostly
   two colours (lettering over a photo, a gradient) is only protected, not split.
3. A stitch is a letter stitch when enough of it (:data:`COVER`) is letter, so a stroke
   thinner than a stitch still gets its stitch instead of turning into a muddy colour.
4. Those stitches are protected from the tidy-up steps.

Without the text finder (it ships with the app) nothing changes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.lab import Array, delta_e_2000, srgb8_to_lab

MIN_SCORE = 0.85
"""How sure the reader must be that a line is text."""
MIN_CHARACTERS = 2
"""Letters or digits a line needs to count as text."""
SAMPLES = 8
"""Each stitch is judged from SAMPLES × SAMPLES points of the full-size picture."""
COVER = 0.35
"""A stitch is a letter stitch when at least this share of it is letter."""
TWO_TONE = 0.8
"""A line is split into two colours only when this share of its points is within
:data:`FIT_DELTA_E` of one of the two."""
FIT_DELTA_E = 14.0
FIT_SAMPLE = 20000
SEED = 20261221
READABLE = 5
"""Letters shorter than this many stitches are hard to read: the report says so."""
CAP_SHARE = 0.7
"""Capital letters fill about this share of the line box the reader gives."""
MAX_SIDE = 2000
"""Big pictures are shrunk to this before reading (enough for any line worth stitching)."""
_LETTERS = re.compile(r"[0-9A-Za-zÀ-ÿ]")


@dataclass
class TextAreas:
    """Per stitch: ``protect`` (lettering, kept by the tidy-up), ``split`` (stitches
    whose colour is set from the two-colour split) and ``lab`` (that colour)."""

    protect: NDArray[np.bool_]
    split: NDArray[np.bool_]
    lab: Array
    lines: int = 0
    smallest: float | None = None
    """Height in stitches of the smallest capital letters found."""
    words: list[str] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return self.lines > 0

    def readable_width(self, width: int) -> int | None:
        """The chart width that makes the smallest letters :data:`READABLE` tall, when
        they're shorter than that now."""
        if self.smallest is None or self.smallest >= READABLE:
            return None
        return int(np.ceil(width * READABLE / self.smallest / 10) * 10)


@lru_cache(maxsize=1)
def _engine() -> Any:
    from app.progress_import.pk_threads import _engine as shared

    return shared()


@dataclass(frozen=True)
class Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    """Box as shares (0–1) of the picture."""


def find_lines(image: Image.Image) -> list[Line]:
    """Lines of text in the picture that read clearly (see the module notes)."""
    picture = image.convert("RGB")
    scale = min(1.0, MAX_SIDE / max(picture.size))
    if scale < 1:
        picture = picture.resize(
            (round(picture.width * scale), round(picture.height * scale)),
            Image.Resampling.LANCZOS,
        )
    try:
        result = _engine()(np.asarray(picture), use_cls=False)
    except Exception:  # noqa: BLE001 - a reader failure must never stop Create
        return []
    w, h = picture.size
    lines = []
    for box, text, score in zip(
        result.boxes if result.boxes is not None else [],
        result.txts or (),
        result.scores or (),
        strict=False,
    ):
        text = str(text).strip()
        if float(score) < MIN_SCORE or len(_LETTERS.findall(text)) < MIN_CHARACTERS:
            continue
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        lines.append(Line(text, min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h))
    return lines


def _two_colours(points: Array) -> tuple[Array, NDArray[np.bool_], float] | None:
    """Split Lab points into two colours: (the two, which points are the rarer one,
    share of points close to their colour). None when there's only one colour."""
    light = points[:, 0]
    low, high = np.percentile(light, 10), np.percentile(light, 90)
    if high - low < 8:
        return None
    # The two colours are found from a sample of the points (fast), then every point is
    # given to the nearer one.
    sample = points
    if len(points) > FIT_SAMPLE:
        pick = np.random.default_rng(SEED).choice(len(points), FIT_SAMPLE, replace=False)
        sample = points[pick]
    sample_light = sample[:, 0]
    centres = np.array(
        [sample[sample_light <= low].mean(axis=0), sample[sample_light >= high].mean(axis=0)]
    )
    for _ in range(8):
        distance = np.stack([delta_e_2000(sample, c[None, :]) for c in centres])
        nearest = distance.argmin(axis=0)
        for k in (0, 1):
            if (nearest == k).any():
                centres[k] = sample[nearest == k].mean(axis=0)
    distance = np.stack([delta_e_2000(points, c[None, :]) for c in centres])
    nearest = distance.argmin(axis=0)
    rare = int(np.argmin(np.bincount(nearest, minlength=2)))
    if rare == 1:
        centres = centres[::-1]
    fit = float((distance.min(axis=0) < FIT_DELTA_E).mean())
    return centres, nearest == rare, fit


def text_areas(image: Image.Image, width: int, height: int) -> TextAreas:
    """Where the lettering is, per stitch, for a chart of ``width`` × ``height``."""
    protect = np.zeros((height, width), dtype=bool)
    split = np.zeros((height, width), dtype=bool)
    lab = np.zeros((height, width, 3), dtype=np.float64)
    lines = find_lines(image)
    smallest: float | None = None
    rgb = image.convert("RGB")
    for line in lines:
        # A little room around the line, so letter edges aren't cut.
        pad_x = (line.x1 - line.x0) * 0.02
        pad_y = (line.y1 - line.y0) * 0.15
        sx0 = max(0, int(np.floor((line.x0 - pad_x) * width)))
        sy0 = max(0, int(np.floor((line.y0 - pad_y) * height)))
        sx1 = min(width, int(np.ceil((line.x1 + pad_x) * width)))
        sy1 = min(height, int(np.ceil((line.y1 + pad_y) * height)))
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            continue
        caps = (line.y1 - line.y0) * height * CAP_SHARE
        smallest = caps if smallest is None else min(smallest, caps)
        protect[sy0:sy1, sx0:sx1] = True
        # The same stitches, at SAMPLES × SAMPLES points each, from the full picture.
        box = (
            sx0 / width * rgb.width,
            sy0 / height * rgb.height,
            sx1 / width * rgb.width,
            sy1 / height * rgb.height,
        )
        cw, ch = sx1 - sx0, sy1 - sy0
        patch = rgb.resize((cw * SAMPLES, ch * SAMPLES), Image.Resampling.LANCZOS, box=box)
        points = srgb8_to_lab(np.asarray(patch)).reshape(-1, 3)
        split_up = _two_colours(points)
        if split_up is None or split_up[2] < TWO_TONE:
            continue
        centres, letter, _ = split_up
        cover = letter.reshape(ch, SAMPLES, cw, SAMPLES).mean(axis=(1, 3))
        is_letter = cover >= COVER
        lab[sy0:sy1, sx0:sx1] = np.where(is_letter[..., None], centres[0], centres[1])
        split[sy0:sy1, sx0:sx1] = True
    return TextAreas(
        protect=protect,
        split=split,
        lab=lab,
        lines=len(lines),
        smallest=None if smallest is None else round(smallest, 1),
        words=[line.text for line in lines],
    )


def with_text(lab: Array, areas: TextAreas | None) -> Array:
    """The prepared picture with the lettering's two-colour split put in."""
    if areas is None or not areas.split.any():
        return lab
    return np.where(areas.split[..., None], areas.lab, lab)

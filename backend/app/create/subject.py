"""Create mode: the picture's main subject (addendum §4.5; ADR 0027).

A cut-out model (U²-Net, Apache 2.0, as published by its authors) gives each part of
the picture a 0–1 "subject" score on the CPU, in about a second.

- The subject counts more when colours are chosen, so a small subject on a big plain
  background (swans on snow) gets its own shades instead of losing them to the sky.
- **Leave the background unstitched** uses it to find the background, plain or busy.

The model file is never in git: the Docker build fetches it with a checksum (like the
face model, ADR 0025). Without it there is no subject map, and the background falls
back to the plain-border rule in :func:`app.create.image.background_mask`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.regions import components

MODEL_NAME = "u2net.onnx"
MODEL_SHA256 = "8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491"
MODEL_PLACES = (
    Path("/app/models") / MODEL_NAME,  # the Docker image
    Path(__file__).resolve().parents[2] / "models" / MODEL_NAME,  # backend/models (ignored)
)
SIDE = 320
"""The model's input size."""
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
SUBJECT_WEIGHT = 1.0
"""Stitches on the subject count up to (1 + this) times as much when choosing colours."""
MIN_SUBJECT = 0.02
MAX_SUBJECT = 0.95
"""A "subject" covering less or more of the picture than this isn't one: no map."""
KEEP = 0.5
"""Stitches scoring at least this are kept when the background is left unstitched."""
MIN_PIECE = 6
"""Kept or removed pieces smaller than this many stitches join their surroundings."""


def model_path() -> Path | None:
    configured = os.environ.get("STITCHHAVEN_SUBJECT_MODEL")
    for place in (Path(configured),) if configured else MODEL_PLACES:
        if place.is_file():
            return place
    return None


@lru_cache(maxsize=1)
def _session(path: str) -> Any:
    import onnxruntime as ort  # type: ignore[import-untyped]

    options = ort.SessionOptions()
    options.log_severity_level = 3
    return ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])


def raw_map(image: Image.Image) -> NDArray[np.float32] | None:
    """The model's 0–1 subject score at ``SIDE`` × ``SIDE``, or None without the model."""
    path = model_path()
    if path is None:
        return None
    x = np.asarray(image.convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS))
    x = ((x.astype(np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)[None]
    session = _session(str(path))
    out = session.run(None, {session.get_inputs()[0].name: x.astype(np.float32)})[0][0, 0]
    low, high = float(out.min()), float(out.max())
    if high - low < 1e-6:
        return None
    return np.asarray((out - low) / (high - low), dtype=np.float32)


def at_stitches(score: NDArray[np.float32], width: int, height: int) -> NDArray[np.float32]:
    """``score`` averaged down to one value per stitch."""
    big = Image.fromarray(score).resize((width * 4, height * 4), Image.Resampling.BILINEAR)
    cells = np.asarray(big, dtype=np.float32).reshape(height, 4, width, 4)
    return np.asarray(cells.mean(axis=(1, 3)), dtype=np.float32)


def subject_map(image: Image.Image, width: int, height: int) -> NDArray[np.float32] | None:
    """0–1 per stitch: how much each stitch is the picture's main subject. None without
    the model, or when no clear subject stands out."""
    score = raw_map(image)
    if score is None:
        return None
    stitches = at_stitches(score, width, height)
    share = float((stitches >= KEEP).mean())
    if not MIN_SUBJECT <= share <= MAX_SUBJECT:
        return None
    return stitches


def weight(subject: NDArray[np.float32] | None) -> NDArray[np.float64] | None:
    """How much each stitch counts when choosing colours (1 off the subject)."""
    if subject is None:
        return None
    return np.asarray(1.0 + SUBJECT_WEIGHT * subject, dtype=np.float64)


def _tidy(keep: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Pieces under :data:`MIN_PIECE` stitches (specks of background inside the subject,
    or of subject in the background) join what surrounds them."""
    keep = keep.copy()
    for value in (True, False):
        labels, sizes = components(keep.astype(np.int32) + 1)
        for label, size in enumerate(sizes):
            if size < MIN_PIECE:
                piece = labels == label
                if bool(keep[piece].all()) == value:
                    keep[piece] = not value
    return keep


def background(subject: NDArray[np.float32]) -> NDArray[np.bool_]:
    """True where the stitch is background (to leave unstitched)."""
    return np.asarray(~_tidy(subject >= KEEP))


MARGIN = 0.08
"""Space left around the subject by "Crop to the subject", as a share of its size."""


def subject_box(image: Image.Image) -> tuple[float, float, float, float] | None:
    """The subject's box with a margin, as (x, y, w, h) shares of the picture, or None
    without the model or a clear subject."""
    score = raw_map(image)
    if score is None:
        return None
    keep = score >= KEEP
    share = float(keep.mean())
    if not MIN_SUBJECT <= share <= MAX_SUBJECT:
        return None
    labels, sizes = components(keep.astype(np.int32) + 1)
    # Only the pieces of subject big enough to matter (not a stray speck).
    big = np.zeros_like(keep)
    for label, size in enumerate(sizes):
        if size >= 0.02 * keep.sum():
            piece = labels == label
            if keep[piece].all():
                big |= piece
    ys, xs = np.nonzero(big)
    if len(xs) == 0:
        return None
    side = float(SIDE)
    x0, x1 = float(np.min(xs)) / side, float(np.max(xs) + 1) / side
    y0, y1 = float(np.min(ys)) / side, float(np.max(ys) + 1) / side
    mx, my = (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
    x0, y0 = max(0.0, x0 - mx), max(0.0, y0 - my)
    x1, y1 = min(1.0, x1 + mx), min(1.0, y1 + my)
    return round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)

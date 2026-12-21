"""Create mode, stages 1 and 6: faces and eyes (addendum §4.1; ADR 0025).

Faces are found with YuNet, OpenCV's small face detector (MIT licence, about 230 kB).
The model file is downloaded with a fixed checksum when the image is built and is never
in the repository; it runs on the CPU, offline. Without it (a development checkout,
say), Create still works: it just doesn't know where the faces are.

What faces are used for:

- :func:`importance`: faces count most when threads are chosen, and the middle of the
  picture a little more than its edges, so a face gets enough skin shades even when the
  background is busy.
- :func:`feature_mask`: small dark spots inside a face (eyes, brows, nostrils, the mouth
  line) that the clean-up must not smooth away.
- :func:`fix_eyes`: every eye gets a clean dark pupil, the same size in both eyes, and
  on a big enough face a highlight (addendum §4.1 stage 6).

Everything but :func:`detect_faces` is a pure function of arrays.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.lab import Array
from app.create.regions import Grid, components

MODEL_NAME = "face_detection_yunet_2023mar.onnx"
MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
MODEL_PLACES = (
    Path("/app/models") / MODEL_NAME,  # the Docker image
    Path(__file__).resolve().parents[2] / "models" / MODEL_NAME,  # backend/models (ignored)
)
MIN_SCORE = 0.75
DETECT_SIDE = 640
"""The picture's long side while looking for faces."""

FACE_WEIGHT = 3.0
CENTRE_WEIGHT = 0.5
"""The middle of the picture counts up to this much more than its corners."""
FEATURE_DARKER = 12.0
"""A feature is at least this much darker (L) than the face around it."""
MIN_EYE_FACE = 10
"""Faces narrower than this (in stitches) are too small for eye rules."""
BIG_EYE_FACE = 30
HIGHLIGHT_L = 80.0
"""A highlight thread is at least this light."""
"""From this face width, pupils are 2 × 2 stitches with a highlight."""


@dataclass(frozen=True)
class Face:
    """A face, in stitches (x right, y down)."""

    x: float
    y: float
    w: float
    h: float
    eyes: tuple[tuple[float, float], tuple[float, float]]
    score: float

    def scaled(self, sx: float, sy: float) -> Face:
        (ax, ay), (bx, by) = self.eyes
        return Face(
            self.x * sx,
            self.y * sy,
            self.w * sx,
            self.h * sy,
            ((ax * sx, ay * sy), (bx * sx, by * sy)),
            self.score,
        )


def model_path() -> Path | None:
    configured = os.environ.get("STITCHHAVEN_FACE_MODEL")
    for place in (Path(configured),) if configured else MODEL_PLACES:
        if place.is_file():
            return place
    return None


@lru_cache(maxsize=1)
def _detector(path: str) -> Any:
    import cv2

    return cv2.FaceDetectorYN.create(path, "", (DETECT_SIDE, DETECT_SIDE), MIN_SCORE, 0.3, 50)


def detect_faces(image: Image.Image, width: int, height: int) -> list[Face]:
    """Faces in ``image``, in the stitches of a ``width`` × ``height`` chart of it.
    Empty when the model isn't installed."""
    path = model_path()
    if path is None:
        return []
    import cv2

    scale = DETECT_SIDE / max(image.size)
    small = image.convert("RGB").resize(
        (max(1, round(image.size[0] * scale)), max(1, round(image.size[1] * scale)))
    )
    bgr = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)
    detector = _detector(str(path))
    detector.setInputSize((bgr.shape[1], bgr.shape[0]))
    _, found = detector.detect(bgr)
    if found is None:
        return []
    sx, sy = width / bgr.shape[1], height / bgr.shape[0]
    faces = []
    for row in found:
        x, y, w, h = (float(v) for v in row[:4])
        right_eye = (float(row[4]), float(row[5]))
        left_eye = (float(row[6]), float(row[7]))
        faces.append(Face(x, y, w, h, (right_eye, left_eye), float(row[14])).scaled(sx, sy))
    return faces


def face_mask(faces: Sequence[Face], height: int, width: int) -> NDArray[np.bool_]:
    """An ellipse over each face box (a little wider, for cheeks and chin)."""
    out = np.zeros((height, width), dtype=bool)
    if not faces:
        return out
    yy, xx = np.mgrid[0:height, 0:width]
    for face in faces:
        cx, cy = face.x + face.w / 2, face.y + face.h / 2
        rx, ry = 0.6 * face.w, 0.6 * face.h
        out |= ((xx + 0.5 - cx) / max(rx, 0.5)) ** 2 + ((yy + 0.5 - cy) / max(ry, 0.5)) ** 2 <= 1
    return out


def feature_mask(lab: Array, faces: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Small dark spots and lines inside faces: eyes, brows, nostrils, the mouth.

    A stitch is a feature when it lies in a face, is at least :data:`FEATURE_DARKER`
    darker than the median of the 7 × 7 stitches around it, and its dark spot is small
    (eyes, not hair)."""
    if not faces.any():
        return np.zeros(faces.shape, dtype=bool)
    h, w = faces.shape
    light = lab[..., 0]
    padded = np.pad(light, 3, mode="edge")
    stack = np.stack([padded[dy : dy + h, dx : dx + w] for dy in range(7) for dx in range(7)])
    dark = faces & (light <= np.median(stack, axis=0) - FEATURE_DARKER)
    if not dark.any():
        return dark
    labels, sizes = components(dark.astype(np.int32))
    limit = max(4, int(0.03 * faces.sum()))
    keep = np.zeros_like(dark)
    for label, size in enumerate(sizes):
        region = labels == label
        if dark[region].all() and size <= limit:
            keep |= region
    return np.asarray(keep)


def importance(faces: NDArray[np.bool_]) -> Array:
    """How much each stitch counts when threads are chosen (1 = ordinary)."""
    h, w = faces.shape
    yy, xx = np.mgrid[0:h, 0:w]
    centre = 1 - np.hypot((yy - h / 2) / (h / 2), (xx - w / 2) / (w / 2)) / np.sqrt(2)
    return np.asarray(1 + CENTRE_WEIGHT * centre + (FACE_WEIGHT - 1) * faces, dtype=np.float64)


def eye_windows(faces: Sequence[Face], height: int, width: int) -> NDArray[np.bool_]:
    """The stitches around each eye of a face big enough for eye rules: protected."""
    out = np.zeros((height, width), dtype=bool)
    for face in faces:
        if face.w < MIN_EYE_FACE:
            continue
        reach = 2 if face.w >= BIG_EYE_FACE else 1
        for ex, ey in face.eyes:
            cx, cy = int(ex), int(ey)
            out[
                max(0, cy - reach) : min(height, cy + reach + 1),
                max(0, cx - reach) : min(width, cx + reach + 1),
            ] = True
    return out


def fix_eyes(grid: Grid, palette_lab: Array, faces: Sequence[Face]) -> Grid:
    """Each eye of a face at least :data:`MIN_EYE_FACE` stitches wide gets a clean dark
    pupil: the darkest thread already around that eye, 1 stitch (2 × 2 on a face of
    :data:`BIG_EYE_FACE` or more, with the chart's lightest thread as a highlight in its
    top-left stitch when that thread is near-white). Both eyes of a face get the same
    size."""
    if len(palette_lab) == 0:
        return grid
    grid = grid.copy()
    height, width = grid.shape
    light = np.concatenate([[100.0], palette_lab[:, 0]])  # index 0: fabric, counted light
    used = np.unique(grid[grid > 0])
    if used.size == 0:
        return grid
    spark = int(used[np.argmax(light[used])])  # the lightest thread the chart uses
    for face in faces:
        if face.w < MIN_EYE_FACE:
            continue
        big = face.w >= BIG_EYE_FACE
        for ex, ey in face.eyes:
            cx, cy = int(ex), int(ey)
            if not (0 <= cx < width and 0 <= cy < height):
                continue
            window = grid[max(0, cy - 2) : cy + 3, max(0, cx - 2) : cx + 3]
            stitched = window[window > 0]
            if stitched.size == 0:
                continue
            pupil = int(stitched[np.argmin(light[stitched])])
            if big:
                top, left = max(0, cy - 1), max(0, cx - 1)
                grid[top : top + 2, left : left + 2] = pupil
                if light[spark] >= HIGHLIGHT_L and light[spark] - light[pupil] >= 40:
                    grid[top, left] = spark
            else:
                grid[cy, cx] = pupil
    return grid

"""Vectorised colour maths for Create mode (same formulas as ``app.colour``)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

_WHITE = np.array([0.95047, 1.0, 1.08883])
_SRGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
_XYZ_TO_SRGB = np.linalg.inv(_SRGB_TO_XYZ)
_E = (6 / 29) ** 3


def srgb8_to_lab(rgb: NDArray[np.uint8] | Array) -> Array:
    """(..., 3) sRGB 0..255 → (..., 3) Lab D65."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = linear @ _SRGB_TO_XYZ.T / _WHITE
    f = np.where(xyz > _E, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack(
        [116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])],
        axis=-1,
    )


def lab_to_srgb8(lab: Array) -> NDArray[np.uint8]:
    """(..., 3) Lab → (..., 3) sRGB 0..255 (clipped)."""
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], axis=-1)
    xyz = np.where(f > 6 / 29, f**3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * _WHITE
    linear = np.clip(xyz @ _XYZ_TO_SRGB.T, 0, 1)
    c = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.asarray(np.round(np.clip(c, 0, 1) * 255), dtype=np.uint8)


def delta_e_2000(lab1: Array, lab2: Array) -> Array:
    """CIEDE2000 with broadcasting: (..., 3) and (..., 3) → (...)."""
    lab1 = np.asarray(lab1, dtype=np.float64)
    lab2 = np.asarray(lab2, dtype=np.float64)
    l1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    l2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    c1 = np.hypot(a1, b1)
    c2 = np.hypot(a2, b2)
    c7 = ((c1 + c2) / 2) ** 7
    g = 0.5 * (1 - np.sqrt(c7 / (c7 + 25.0**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    h1p = np.where((a1p == 0) & (b1 == 0), 0.0, h1p)
    h2p = np.where((a2p == 0) & (b2 == 0), 0.0, h2p)
    zero = c1p * c2p == 0
    dh = h2p - h1p
    dhp = np.where(zero, 0.0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    d_hp = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dhp / 2))
    lp = (l1 + l2) / 2
    cp = (c1p + c2p) / 2
    hsum = h1p + h2p
    hp = np.where(
        zero,
        hsum,
        np.where(
            np.abs(h1p - h2p) <= 180,
            hsum / 2,
            np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2),
        ),
    )
    t = (
        1
        - 0.17 * np.cos(np.radians(hp - 30))
        + 0.24 * np.cos(np.radians(2 * hp))
        + 0.32 * np.cos(np.radians(3 * hp + 6))
        - 0.20 * np.cos(np.radians(4 * hp - 63))
    )
    d_theta = 30 * np.exp(-(((hp - 275) / 25) ** 2))
    cp7 = cp**7
    r_c = 2 * np.sqrt(cp7 / (cp7 + 25.0**7))
    s_l = 1 + (0.015 * (lp - 50) ** 2) / np.sqrt(20 + (lp - 50) ** 2)
    s_c = 1 + 0.045 * cp
    s_h = 1 + 0.015 * cp * t
    r_t = -np.sin(np.radians(2 * d_theta)) * r_c
    dl = (l2 - l1) / s_l
    dc = (c2p - c1p) / s_c
    dhh = d_hp / s_h
    return np.asarray(np.sqrt(dl**2 + dc**2 + dhh**2 + r_t * dc * dhh), dtype=np.float64)


CHUNK = 8192
"""StitchHaven: colours are matched in pieces of this many, spread over all CPU cores
(numpy's sums run in parallel threads). Same answer as all at once."""


def _workers() -> int:
    configured = os.environ.get("STITCHHAVEN_COLOUR_THREADS")
    if configured and configured.isdigit():
        return max(1, int(configured))
    return max(1, min(8, os.cpu_count() or 1))


@lru_cache(maxsize=1)
def _pool() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=_workers(), thread_name_prefix="stitchhaven-colour")


def _nearest_part(colours: Array, palette: Array) -> tuple[NDArray[np.intp], Array]:
    distances = delta_e_2000(colours[:, None, :], palette[None, :, :])
    index = np.argmin(distances, axis=1)
    return index, distances[np.arange(len(colours)), index]


def nearest(colours: Array, palette: Array) -> tuple[NDArray[np.intp], Array]:
    """For each colour (N, 3), the index of the nearest palette colour (K, 3) by ΔE2000."""
    colours = np.asarray(colours, dtype=np.float64)
    palette = np.asarray(palette, dtype=np.float64)
    if len(colours) * len(palette) <= CHUNK * 64 or _workers() == 1:
        return _nearest_part(colours, palette)
    parts = list(
        _pool().map(
            lambda start: _nearest_part(colours[start : start + CHUNK], palette),
            range(0, len(colours), CHUNK),
        )
    )
    return (
        np.concatenate([p[0] for p in parts]),
        np.concatenate([p[1] for p in parts]),
    )

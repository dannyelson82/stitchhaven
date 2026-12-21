"""Create mode, stages 1–2: load, prepare and shrink the image (addendum §4.1).

Colour management: the embedded ICC profile (iPhone photos are Display P3) is
converted to sRGB with littleCMS (Pillow ImageCms, perceptual intent), then to
Lab. Untagged images are sRGB. P3 is never read as if it were sRGB.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms, ImageOps

from app.create.lab import Array, delta_e_2000, srgb8_to_lab

MAX_IMAGE_PIXELS = 40_000_000
WORK_LONG_SIDE = 2048
_SRGB = ImageCms.createProfile("sRGB")


class ImageError(ValueError):
    """The upload isn't a usable picture (message is for the user)."""


@dataclass(frozen=True)
class Crop:
    """Fractions of the image (0..1): left, top, width, height."""

    x: float = 0.0
    y: float = 0.0
    w: float = 1.0
    h: float = 1.0


def load_rgb(data: bytes, long_side: int = 0) -> Image.Image:
    """Decoded, upright, colour-managed sRGB picture (long side at most 2048, or
    ``long_side`` if given)."""
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        image: Image.Image = Image.open(io.BytesIO(data))
        image.load()
    except (OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ImageError(
            "This file isn't a picture StitchHaven can read (JPEG, PNG, WebP)."
        ) from exc
    image = ImageOps.exif_transpose(image) or image
    icc = image.info.get("icc_profile")
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)
    image = image.convert("RGB")
    if icc:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            converted = ImageCms.profileToProfile(
                image, source, _SRGB, renderingIntent=ImageCms.Intent.PERCEPTUAL, outputMode="RGB"
            )
            if converted is not None:
                image = converted
        except (ImageCms.PyCMSError, OSError):
            pass  # broken profile: treat as sRGB
    limit = long_side or WORK_LONG_SIDE
    if max(image.size) > limit:
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    return image


def crop(image: Image.Image, box: Crop) -> Image.Image:
    w, h = image.size
    left = int(round(min(max(box.x, 0), 1) * w))
    top = int(round(min(max(box.y, 0), 1) * h))
    right = int(round(min(max(box.x + box.w, 0), 1) * w))
    bottom = int(round(min(max(box.y + box.h, 0), 1) * h))
    if right - left < 8 or bottom - top < 8:
        raise ImageError("The crop is too small.")
    return image.crop((left, top, right, bottom))


def fit(image: Image.Image, width: int, height: int) -> Image.Image:
    """StitchHaven: ``image`` trimmed evenly from two sides to the ``width`` × ``height``
    shape, so a chart of a chosen size is never stretched."""
    w, h = image.size
    if abs(w * height - h * width) <= max(w, h):  # already that shape (within a pixel)
        return image
    if w * height > h * width:  # too wide
        new_w = max(1, round(h * width / height))
        left = (w - new_w) // 2
        return image.crop((left, 0, left + new_w, h))
    new_h = max(1, round(w * height / width))
    top = (h - new_h) // 2
    return image.crop((0, top, w, top + new_h))


def stitch_height(image: Image.Image, width: int) -> int:
    return max(1, round(width * image.size[1] / image.size[0]))


def _lift(lab: Array, contrast: float, saturation: float) -> Array:
    """Slight contrast (L stretched between the 1st and 99th percentile) and saturation."""
    if contrast <= 0 and saturation <= 0:
        return lab
    out = lab.copy()
    lo, hi = np.percentile(lab[..., 0], [1, 99])
    if hi - lo > 5:
        stretched = np.clip((lab[..., 0] - lo) / (hi - lo) * 100, 0, 100)
        out[..., 0] = lab[..., 0] + contrast * (stretched - lab[..., 0])
    out[..., 1:] *= 1 + saturation
    return out


def bilateral(lab: Array, radius: int, sigma_space: float, sigma_colour: float) -> Array:
    """Edge-preserving smoothing in Lab (Euclidean colour distance for speed)."""
    if radius <= 0:
        return lab
    h, w, _ = lab.shape
    padded = np.pad(lab, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    total = np.zeros_like(lab)
    weights = np.zeros((h, w))
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            shifted = padded[radius + dy : radius + dy + h, radius + dx : radius + dx + w]
            colour = np.sum((shifted - lab) ** 2, axis=-1)
            weight = np.exp(
                -(dx * dx + dy * dy) / (2 * sigma_space**2) - colour / (2 * sigma_colour**2)
            )
            total += shifted * weight[..., None]
            weights += weight
    return np.asarray(total / weights[..., None], dtype=np.float64)


def prepared_lab(
    image: Image.Image,
    width: int,
    height: int,
    *,
    smooth: int,
    contrast: float,
    saturation: float,
    pixel_art: bool = False,
) -> Array:
    """Stage 1–2: (height, width, 3) Lab, one value per stitch.

    The picture is first resized to 4× the stitch size, lifted and smoothed
    there, then area-averaged in Lab (4×4 blocks) down to one value per stitch.
    Pixel art skips all of that: nearest-neighbour, exact pixels.
    """
    if pixel_art:
        small = image.resize((width, height), Image.Resampling.NEAREST)
        return srgb8_to_lab(np.asarray(small))
    factor = 4
    work = image.resize((width * factor, height * factor), Image.Resampling.LANCZOS)
    lab = srgb8_to_lab(np.asarray(work))
    lab = _lift(lab, contrast, saturation)
    if smooth > 0:
        lab = bilateral(lab, radius=smooth, sigma_space=smooth, sigma_colour=8.0)
    blocks = lab.reshape(height, factor, width, factor, 3)
    return np.asarray(blocks.mean(axis=(1, 3)), dtype=np.float64)


def background_mask(lab: Array, threshold: float = 7.0) -> NDArray[np.bool_]:
    """CPU fallback for background removal: the border colour, flooded inwards.

    Starts from every border cell close (ΔE2000 < ``threshold``) to the border's
    median colour and grows through 4-connected neighbours whose colour stays close
    to it. Returns True for background. Gives up (all False) when less than 40 % of
    the border matches, i.e. there's no plain background.
    """
    h, w, _ = lab.shape
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    reference = np.median(border, axis=0)
    close = delta_e_2000(lab, reference[None, None, :]) < threshold
    edge = np.zeros((h, w), dtype=bool)
    edge[0], edge[-1], edge[:, 0], edge[:, -1] = close[0], close[-1], close[:, 0], close[:, -1]
    if edge.sum() < 0.4 * (2 * (h + w) - 4):
        return np.zeros((h, w), dtype=bool)
    mask = edge.copy()
    while True:
        grown = mask.copy()
        grown[1:] |= mask[:-1]
        grown[:-1] |= mask[1:]
        grown[:, 1:] |= mask[:, :-1]
        grown[:, :-1] |= mask[:, 1:]
        grown &= close
        if (grown == mask).all():
            return mask
        mask = grown

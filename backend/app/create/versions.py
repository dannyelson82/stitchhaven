"""Create mode: make the versions (Beginner, Classic designer, Detailed) at the same time.

Each version is one job. With more than one CPU core, jobs run side by side in worker
processes (separate processes, so even the step-by-step tidy-up runs in parallel). The
workers are started once and reused. Set ``STITCHHAVEN_CREATE_PARALLEL=false`` to make
versions one after another in the server process (the same results, just slower).
"""

from __future__ import annotations

import multiprocessing
import os
from collections.abc import Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.backstitch import with_outlines
from app.create.faces import Face
from app.create.image import background_mask, prepared_lab
from app.create.pipeline import CatalogueThread, Conversion, convert
from app.create.presets import Preset
from app.create.subject import background as subject_background
from app.create.subject import weight as subject_weight
from app.create.text import TextAreas, with_text


@dataclass
class Job:
    image: Image.Image
    width: int
    height: int
    preset: Preset
    catalogue: list[CatalogueThread]
    fabric_lab: tuple[float, float, float]
    remove_background: bool
    outlines: bool
    faces: Sequence[Face]
    subject: NDArray[np.float32] | None
    text: TextAreas


def make_one(job: Job) -> Conversion:
    """One version, start to finish."""
    p = job.preset
    lab = prepared_lab(
        job.image,
        job.width,
        job.height,
        smooth=p.smooth,
        contrast=p.contrast,
        saturation=p.saturation,
        pixel_art=p.pixel_art,
    )
    if not p.pixel_art:
        lab = with_text(lab, job.text)  # ADR 0029
    background = None
    if job.remove_background:  # ADR 0027
        background = (
            subject_background(job.subject) if job.subject is not None else background_mask(lab)
        )
    result = convert(
        lab,
        job.catalogue,
        p,
        fabric_lab=job.fabric_lab,
        background=background,
        faces=() if p.pixel_art else job.faces,
        subject=None if p.pixel_art else subject_weight(job.subject),
        keep=None if p.pixel_art else job.text.protect,
    )
    if not p.pixel_art and job.text.found:
        result.text_lines = job.text.lines
        result.text_readable_width = job.text.readable_width(job.width)
    if job.outlines and not p.pixel_art:  # ADR 0025
        result = with_outlines(result, job.image, job.catalogue)
    return result


def _parallel() -> bool:
    if os.environ.get("STITCHHAVEN_CREATE_PARALLEL", "true").lower() in ("0", "false", "no"):
        return False
    return (os.cpu_count() or 1) > 1


def _share_cores() -> None:
    """In a worker: split the cores between the versions running side by side."""
    per = max(1, (os.cpu_count() or 1) // WORKERS)
    os.environ["STITCHHAVEN_COLOUR_THREADS"] = str(per)


WORKERS = 3


@lru_cache(maxsize=1)
def _workers() -> Executor:
    # "spawn": fresh processes, safe next to the web server's threads.
    return ProcessPoolExecutor(
        max_workers=WORKERS,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_share_cores,
    )


def make_all(jobs: Sequence[Job]) -> list[Conversion]:
    """Every job's version, in order: side by side when possible."""
    if len(jobs) < 2 or not _parallel():
        return [make_one(job) for job in jobs]
    try:
        return list(_workers().map(make_one, jobs))
    except (BrokenProcessPool, OSError, RuntimeError):
        # A worker died (out of memory, say): start fresh next time, finish here now.
        _workers.cache_clear()
        return [make_one(job) for job in jobs]

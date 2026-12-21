"""Thread swaps from Pattern Keeper (ADR 0018).

Pattern Keeper lets you swap a chart's thread for another (when the original isn't
available), but its progress export doesn't carry the swaps. Its thread list does: each
row shows a symbol, the thread number in use and, in brackets, the stitches still left.
So swaps are found by comparing three things:

1. the chart (from its PDF): each thread's number and its squares;
2. the progress file: which squares are done, so how many are left per thread;
3. screenshots of Pattern Keeper's thread list: number and stitches left per row.

A row with the chart's own number is the same thread. Another number with exactly the
stitches left of a chart thread is a swap. When the text reader misses a count, the
last thread on each side is paired by elimination and marked for checking. Anything
else is left for the user. Measured on the owner's chart: 25 threads, 10 swaps, 9
found by count and 1 by elimination (its count was misread).
"""

from __future__ import annotations

import io
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import numpy as np
from PIL import Image

_COUNT = re.compile(r"^\((\d+)\)")
_CODE = re.compile(r"(?:^|[^0-9A-Za-z])(B5200|BLANC|ECRU|\d{1,4})$", re.I)
MIN_SCORE = 0.5
"""Text the reader is less sure of than this is ignored."""


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float


@dataclass(frozen=True)
class AppRow:
    code: str
    """Thread number as shown in the app, upper case ("820", "B5200")."""
    left: int | None
    """Stitches left in brackets, or None when it couldn't be read."""


Status = Literal["same", "swap", "check", "missing"]


@dataclass(frozen=True)
class ThreadMatch:
    index: int
    """1-based palette index of the chart thread."""
    chart_code: str
    app_code: str | None
    status: Status
    """same: same number; swap: another number, same stitches left; check: paired by
    elimination, the user should confirm; missing: not found in the screenshots."""


@lru_cache(maxsize=1)
def _engine() -> Any:
    from rapidocr import RapidOCR  # Heavy: only loaded when a screenshot is read.

    return RapidOCR()


def read_words(image: bytes) -> list[Word]:
    """All text on a screenshot, with its box. Models ship with the package: no
    network."""
    picture = Image.open(io.BytesIO(image)).convert("RGB")
    # No orientation step: screenshots are upright, and it turns "(99)" into "(66)".
    result = _engine()(np.asarray(picture), use_cls=False)
    words = []
    for box, text, score in zip(
        result.boxes if result.boxes is not None else [],
        result.txts or (),
        result.scores or (),
        strict=False,
    ):
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        if float(score) >= MIN_SCORE:
            words.append(Word(str(text).strip(), min(xs), min(ys), max(xs), max(ys), float(score)))
    return words


def thread_rows(words: Sequence[Word], known_codes: frozenset[str] | None = None) -> list[AppRow]:
    """Pattern Keeper's thread list rows: "<symbol> <number> ... (<left>)". The count is
    the bracketed number at the right; the number is the nearest text to its left on
    the same line (a symbol read as a character in front of it is dropped).

    A number whose count couldn't be read is kept (count unknown) only if it sits in
    the column of the other thread numbers and, when `known_codes` is given, is a real
    thread number: rulers, buttons and totals elsewhere on the screen are ignored."""
    rows: list[AppRow] = []
    used: set[int] = set()
    columns: list[float] = []
    for count_word in words:
        match = _COUNT.match(count_word.text.replace(" ", ""))
        if match is None:
            continue
        middle = (count_word.y0 + count_word.y1) / 2
        height = count_word.y1 - count_word.y0
        best: tuple[float, int, str] | None = None
        for i, word in enumerate(words):
            if word is count_word or word.x1 > count_word.x0:
                continue
            if abs((word.y0 + word.y1) / 2 - middle) > 0.8 * height:
                continue
            code = _CODE.search(word.text)
            if code is not None and (best is None or word.x0 > best[0]):
                best = (word.x0, i, code.group(1).upper())
        if best is not None:
            used.add(best[1])
            columns.append(words[best[1]].x1)
            rows.append(AppRow(best[2], int(match.group(1))))
    if not columns:
        return rows
    # The thread numbers all end at about the same place on screen.
    low, high = min(columns), max(columns)
    slack = 0.5 * statistics.median(w.y1 - w.y0 for w in words)
    counted = {row.code for row in rows}
    for i, word in enumerate(words):
        if i in used or "(" in word.text or "/" in word.text:
            continue
        code = _CODE.search(word.text)
        if code is None or len(word.text) - len(code.group(1)) > 2:
            continue
        value = code.group(1).upper()
        if value in counted or not (low - slack <= word.x1 <= high + slack):
            continue
        if known_codes is not None and value not in known_codes:
            continue
        rows.append(AppRow(value, None))
        counted.add(value)
    return rows


def merge_rows(shots: Sequence[Sequence[AppRow]]) -> list[AppRow]:
    """Screenshots overlap when scrolling: one row per number, a read count wins."""
    merged: dict[str, AppRow] = {}
    for rows in shots:
        for row in rows:
            known = merged.get(row.code)
            if known is None or (known.left is None and row.left is not None):
                merged[row.code] = row
    return list(merged.values())


def match_threads(chart: Sequence[tuple[str, int]], rows: Sequence[AppRow]) -> list[ThreadMatch]:
    """`chart`: (number, stitches left) per thread, in palette order."""
    free_rows = {row.code: row for row in rows}
    found: dict[int, ThreadMatch] = {}
    for index, (code, _left) in enumerate(chart, start=1):
        if code.upper() in free_rows:
            found[index] = ThreadMatch(index, code, code.upper(), "same")
            free_rows.pop(code.upper())
    for index, (code, left) in enumerate(chart, start=1):
        if index in found:
            continue
        candidates = [row for row in free_rows.values() if row.left == left]
        same_left = [i for i, (_c, n) in enumerate(chart, start=1) if n == left and i not in found]
        if len(candidates) == 1 and len(same_left) == 1:
            found[index] = ThreadMatch(index, code, candidates[0].code, "swap")
            free_rows.pop(candidates[0].code)
    open_threads = [i for i in range(1, len(chart) + 1) if i not in found]
    if len(open_threads) == 1 and len(free_rows) == 1:
        index = open_threads[0]
        found[index] = ThreadMatch(index, chart[index - 1][0], next(iter(free_rows)), "check")
    return [
        found.get(i, ThreadMatch(i, code, None, "missing"))
        for i, (code, _left) in enumerate(chart, start=1)
    ]

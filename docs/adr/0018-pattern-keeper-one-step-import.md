# 0018: A chart, its Pattern Keeper progress and thread swaps in one import

- Status: accepted
- Date: 2026-12-20

## Context
The owner swaps threads in Pattern Keeper when the original isn't available (10 of 25
on his first chart). His rule: always import the swaps, by asking for the pattern and
the Pattern Keeper files and comparing them. Pattern Keeper has no "export all", and
its `.pk_progress` export (ADR 0017) holds no threads. Its thread list on screen does:
symbol, the thread number in use, and the stitches left in brackets.

## Decision
1. The import wizard's Palette step has a **Was this chart in Pattern Keeper?** box. It
   asks for the progress file and screenshots of the thread list.
   `POST /api/imports/{job_id}/pattern-keeper` (in `app/api/pk_import.py`) checks the
   file has one square per square of the chart.
2. Screenshots are read with **RapidOCR** (PP-OCR models in ONNX, bundled in the
   `rapidocr` package, run by `onnxruntime`): CPU, offline, no system install, Apache
   2.0. Checked with the network blocked. Tesseract was the plan for chart keys, but
   it needs a system package and language files, and the owner's screenshots read
   cleanly with RapidOCR. The orientation step is off: screenshots are upright, and it
   turned "(99)" into "(66)".
3. `app/progress_import/pk_threads.py` pairs each bracketed count with the thread
   number on its line, keeping numbers without a count only in the number column and
   only if they're real thread numbers (rulers and buttons are ignored).
4. Matching (pure function), per chart thread, with stitches left from the chart and
   the progress file:
   - **same**: the chart's own number is in the list;
   - **swap**: another number with exactly the same stitches left, when no other open
     thread has that count;
   - **check**: the last thread on each side, paired by elimination;
   - **missing**: otherwise. Nothing is guessed.
5. Swaps are applied to the import's palette straight away (the new number, its name
   and colour from the shipped table, the same symbol). The chart's own thread is kept
   in `replaces`, and **Keep …** puts it back. Sending again starts from the chart's
   numbers.
6. Saving the import creates the chart with the done squares marked: one progress
   change labelled `import:pattern-keeper`, not counted as today's stitching.

## Consequences
- On the owner's chart: all 10 swaps found, and the chart opens at 28 % with the same
  stitches left per thread as Pattern Keeper.
- About 100 MB more in the image (`onnxruntime` and the models); about 2 s per
  screenshot on the CPU. The same reader can serve chart keys (phase 0.9) and can use
  the GPU later (separate image, planned).
- The swaps stay in the import settings (`import_config_json`); the chart's palette
  shows the threads in use.

# 0017: Importing Pattern Keeper progress files

- Status: accepted
- Date: 2026-12-20

## Context
Addendum §7 lists file importers for other apps, to be built only from real exports.
The owner sent a `.pk_progress` file exported by Pattern Keeper on Android, for the
FlossCross chart of ADR 0016, with three screenshots of Pattern Keeper's per-thread
"left to stitch" list (all kept outside the repo, in the test folder).

Measured on that file: a MessagePack document
`["PatternKeeperAndroid", "chart_progress", 1, [2, <chart uuid>, [], <squares>, {}, {}]]`
where `<squares>` has one entry per square of the chart (22,500 for 150 × 150), row by
row from the top left: `nil` (never marked), `[<timestamp>, true]` (done) or
`[<timestamp>, false]` (marked, then unmarked). 6,277 squares were done, exactly
Pattern Keeper's "6277 / 22500", and the squares left per thread match its list for
all 25 threads. Pattern Keeper showed ten threads under other codes (820 for 823, 3371
for 939…) with the same symbols and counts: the owner's substitutions, which the
progress file doesn't carry.

## Decision
1. `app/progress_import/pattern_keeper.py` reads the file with the `msgpack` library
   and checks the header and every square's entry; anything else is refused, never
   guessed.
2. `POST /api/patterns/{id}/progress-import/file` (source `pattern-keeper`) needs the
   file's square count to equal the chart's and returns the same answer as the picture
   import (whole chart, nothing unsure), plus the stitching dates, the unmarked count
   and whether the parts not read yet are non-empty.
3. The app goes to the same check step as pictures (no shift arrows: a file is exact),
   and adds the squares as one undoable change labelled `import:pattern-keeper`, not
   counted as today's stitching.
4. The empty list and maps in the file (probably partial stitches and parking) are not
   read until a sample fills them; the app says when they aren't empty.

## Consequences
- The owner's progress comes across with every square right.
- Thread substitutions made in Pattern Keeper aren't brought across.
- The per-square timestamps could later fill StitchHaven's history by day; not done
  yet, so imports stay out of the daily numbers as before.
- Pattern Keeper on iOS, or other format versions, may differ: such a file is refused
  with a clear message rather than misread.

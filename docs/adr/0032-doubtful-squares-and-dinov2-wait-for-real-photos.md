# 0032: AI for doubtful squares and DINOv2 symbol matching wait for real photos

- Status: accepted
- Date: 2026-12-21

## Context
The last two items of phase 0.10 (SPEC §5.3 step 5 and 7): DINOv2 embeddings to group
symbols in photos, and asking the picture model about doubtful squares. Measured first,
as for key reading (ADR 0031), on drawn charts with the right answer known
(`tests/synth_chart.py`: 6 charts, 6 to 20 colours, symbol, colour and colour-block
styles, 2,000 squares each).

- Scans and ordinary phone photos: **0 wrong squares** on every symbol and colour
  chart. Nothing for an AI judge or a better symbol matcher to fix.
- One colour-block chart: DMC 3865 (Winter White) blocks with no symbol read as empty.
  On white paper they differ by about ΔE 3; a person can't tell either.
- Blurred photos (squares 24 pixels wide, blur 1.6 pixels or more): the grid finder
  takes the bold line every 10 squares for the grid, or finds nothing; where it finds
  the grid, a third of the symbols are too blurred to tell apart. A faint-line mask
  (black-hat) as a second try was tested and dropped: the first try rarely fails
  outright, and symbols at that blur stay unreadable.

These blurred pictures are much worse than a real phone photo of a page (about 40–60
pixels per square). Tuning the engine to them could make real photos worse.

## Decision
- Don't add AI judging of doubtful squares or DINOv2 now.
- Measure again with the owner's real chart photos (OWNER-TODO 7, `chart-photos/`).
  Build either one only if real photos show wrong squares it fixes.
- Phase 0.10 is otherwise done (ADRs 0025–0031).

## Consequences
No 90 MB model in the image and no extra AI step. Photo import stays as it is: unsure
squares are marked for checking in the import wizard.

# 0012: Chart editor, StitchHaven symbols and chart exports

- Status: accepted (symbol count raised to 255 by ADR 0013)
- Date: 2026-12-20

## Context
Roadmap phase 0.7 asks for a grid editor, our own symbol font with assignment rules
(addendum §5), and chart outputs: print PDF, Pattern Keeper PDF, OXS, PNG and CSV
(addendum §6). Editing a chart that already has progress must keep progress on squares
that didn't change and say how many marked stitches a save would unmark.

## Decision
1. **Font.** `tools/build_symbol_font.py` subsets DejaVu Sans Bold (Bitstream Vera
   licence, which asks for a new name on modified fonts) to the 100 symbols in
   `app/symbols.py` and writes `StitchHavenSymbols.ttf`. The roadmap says OFL; the
   DejaVu/Vera licence is just as free for embedding and redistribution, so we kept it
   rather than redraw 100 glyphs. A second copy named "StitchHaven Key" draws the small
   key at the foot of print pages: PDF readers (ours included) take any glyph in the
   chart font for a chart square, so the key needs a different font name.
2. **Assignment** (`symbols.assign`): busiest colours get the lightest symbols, small
   detail colours bold ones, look-alike colours (ΔE2000 < 15) never share a shape
   family. A chart's own symbols win when they're in the set, so a PDF always shows
   what the app shows; "remember my symbols" fills in the rest, and is applied when
   Create starts a chart. People can pick any symbol in the editor; the save step
   warns about look-alike pairs instead of refusing.
3. **PDFs** are drawn with PyMuPDF. Symbols are real text in the embedded font, one
   coloured rectangle under each symbol (`closePath=False`, or PDF readers see the last
   one as a curve). Pattern Keeper PDF: full stitches only on chart pages, ≤ 60
   squares per page side by default, WinStitch-style key headers copied from the
   inherited WinStitch fixture, fractionals/backstitch/knots on separate labelled pages,
   no thumbnail page. Print PDF: cover, page map, 2-square overlap, all stitch types,
   bold line every 10, edge numbers, centre arrows, mini key on each page, full key with
   skeins. Both are checked by reading them back with our own PDF reader
   (`tests/test_chart_pdf.py`), every stitch correct.
4. **Editor** runs in the browser on a copy of the chart; saving sends the whole chart
   (`PUT /patterns/{id}/chart`, with a `dry_run` first). "Unchanged" means the same
   thread (brand + number + blend) in the same place, so reordering the key or adding
   threads costs nothing. Cleared marks are written as one progress event
   (`source="edit"`, not counted as today's stitching) so other devices catch up
   through the normal sync. Lines and knots keep their marks when they're still there
   with the same thread. Parked threads follow their thread; unpick flags stay only on
   unchanged squares.
5. **Session-only helpers.** The protect mask, layer show/lock, selection and the
   trace-over picture live only while the editor is open and are never saved or
   uploaded. "Layers (basic)" means the four stitch kinds (full, half & quarter,
   backstitch, knots), each of which can be hidden or locked.
6. **Undo/redo** keeps up to 60 earlier versions of the whole chart in memory (a
   45,900-square chart is well under 1 MB per step).

## Consequences
- Other devices pick up the new grid the next time they load the library (opening the
  app or the chart); their marks catch up immediately through sync.
- Offline marks queued on another device for lines or knots that moved could land on a
  different line after an edit. Rare; noted here rather than solved.
- A real check of the Pattern Keeper PDF on Android and a printed symbol test sheet are
  still owner tests (docs/plans/OWNER-TODO.md).

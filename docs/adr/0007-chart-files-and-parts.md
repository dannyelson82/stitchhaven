# 0007: Chart files, the .stitchhaven file, and charts made of parts

- Status: accepted
- Date: 2026-12-19

## Context
Phase 0.3 adds the chart formats other programs use (OXS from KG-Chart, WinStitch,
Ursa; PCStitch `.pat`; Pattern Maker `.xsd`), a file to move one chart with its
progress, and charts that arrive as several PDFs or monthly stitch-along parts.
StitchHaven's storage (ADR 0004) has full, half (+ direction), quarter slots,
backstitch and knots, and DMC-coded palette entries.

## Decision
1. **Chart files are exact, so they skip the PDF wizard.** `POST /api/charts/import`
   creates the chart at once and returns a list of plain-English warnings for
   anything it couldn't keep. Nothing is silently recoloured or guessed.
2. **Mapping.** 3/4 stitches → their three corner slots (Addendum §2.1); quarter and
   petite stitches → one slot; halves keep their direction; knots in continuous
   cell coordinates (0.5, 0.5 = centre of the first square); backstitch on the
   grid corners. Straight stitches, curves, beads and special motifs are counted and
   skipped.
3. **Threads.** Plain DMC threads keep their code. Anchor, other brands, blends and
   beads become placeholder threads named `U<n>` (brand "Custom") with their colour
   and a warning; the Threads screen (phase 0.5) will let you pick a real thread.
4. **PAT and XSD readers** are Python ports of stitchx's bounded readers (ISC). Only
   PCStitch 7 and Pattern Maker 4.8.4.12 are read; other versions are refused with
   advice ("export OXS or PDF"). The XSD stitch grid is scrambled with a key stored in
   the same file; undoing that is ordinary reading, not a protection bypass.
   Every count is checked against the bytes left, so a damaged file fails cleanly.
5. **`.stitchhaven` file** = zip with `manifest.json` (format and app version, chart,
   fabric, palette), raw layers, backstitch/knots JSON, progress bitmaps and the event
   history. It reuses the whole-server backup's per-chart dump (`insert_backup_pattern`),
   so new columns reach both. Importing always makes a new chart with new ids.
   A higher `format_version` is refused with "update this server first".
6. **Parts.** Each file is imported on its own, then added to a main chart at a
   column and row (`POST /api/patterns/{id}/parts`). Squares already filled are never
   changed (on overlapping pages the main chart wins; the count is reported), so
   existing progress never moves. The part's own progress comes along; the stored
   history is renumbered when the chart gets wider. Each file is a `chart_sources` row;
   the separate part chart is removed (audited as `chart.part_added`).
7. **Warnings are English text from the server**, not i18n keys, for now: they carry
   details (counts, thread names) that would need many keys. Revisit with phase 0.11.

## Consequences
- Charts from the main desktop programs open without the PDF wizard; OXS goes out
  again for any program that reads it.
- A device that was offline with unsynced marks **while a part was added** would send
  old cell numbers for a wider chart. The guide says to let other devices sync first;
  a grid-version check on sync is planned for the sync work in phase 0.8.
- Real-world PAT/XSD/OXS files haven't been tried yet (only synthetic ones): see
  OWNER-TODO item 9.
- To undo: remove `app/formats/`, `app/stitchhaven_file.py`, `app/chart_parts.py`, the
  routes in `app/api/formats.py` and the Import/Stats additions in the web app. No
  database change was needed (ADR 0004 already has `chart_sources`).
